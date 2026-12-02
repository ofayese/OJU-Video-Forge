"""Provider-neutral speech synthesis for OJU Video Forge.

The narration pipeline speaks one contract, not one vendor. A *speech request*
is produced from persisted, approved narration options plus an explicit
operator selection; a *speech result* carries the generated audio file, the
measured duration, and the provenance that ends up in ``provenance.json``.

Design rules enforced here (AGENTS.md S5/S8/S9, task scope for natural TTS):

* The approved script is never edited. Rate and pronunciation are *rendering*
  controls; a provider that cannot honour a requested control reports it as
  unsupported instead of silently applying its own default.
* Nothing is downloaded, installed, or sent to a third party unless the owner
  configured it. ``espeak-ng`` stays the explicit, opt-in legacy fallback and
  is identifiable as such in the catalog.
* A provider that is declared but unavailable (missing runtime, missing model,
  missing credential, no consent to egress) fails closed with an actionable
  error - it never falls back to another provider automatically.
* Secrets are read from configuration, never logged, and never appear in a
  result, an error string, or provenance.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import threading
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

# The narration container is mono 22.05 kHz PCM (app/narration.py synthesize).
# Providers that speak other rates are resampled to this so the mux path and
# every downstream measurement stay identical across engines.
NARRATION_SAMPLE_RATE = 22050
PROVIDER_IDS = ("espeak_ng", "kokoro", "chatterbox", "elevenlabs")
LEGACY_PROVIDERS = frozenset({"espeak_ng"})
HOSTED_PROVIDERS = frozenset({"elevenlabs"})
# Hosted text egress is bounded far below the provider's per-request limit so a
# single approved narration can never consume an unexpected quota.
HOSTED_MAX_TEXT_CHARS = 2000
# Per-utterance ceilings keep a runaway generator from exhausting the lease or
# the worker's temporary disk before the timing check refuses it.
MAX_UTTERANCE_SECONDS = 120.0
DEFAULT_TIMEOUT_SECONDS = 120.0

# Identity of the neural model a provisioned directory must contain. The
# revision is read from the provisioned manifest (written when an owner
# acquires the weights); when absent it is reported as empty rather than
# guessed, so provenance never claims a commit nobody verified.
KOKORO_WEIGHTS = "kokoro-v1_0.pth"
# ``KModel`` cannot infer the architecture without this file; without a local
# copy the upstream library downloads it from the Hub at load time.
KOKORO_CONFIG = "config.json"
KOKORO_VOICES = "voices"
KOKORO_MANIFEST = "provisioning.json"
# Kokoro's own output rate. The shared finaliser resamples to
# ``NARRATION_SAMPLE_RATE``, so this is recorded, never assumed downstream.
KOKORO_SAMPLE_RATE = 24000
# Segmentation for the generator. Kokoro emits one audio chunk per match, and the
# cancellation hook runs between chunks, so this pattern IS the cancellation
# granularity. Splitting on newlines alone meant an unbroken paragraph became a
# single step that could not be interrupted. Splitting on sentence ends keeps
# ordering and content identical while giving a bounded step size.
KOKORO_SPLIT_PATTERN = r"\n+|(?<=[.!?])\s+"
# A single segment longer than this (no sentence punctuation at all) is
# additionally chunked on clause punctuation, then on whitespace, so the
# worst-case time between cancellation checks stays bounded.
KOKORO_MAX_SEGMENT_CHARS = 400


# --------------------------------------------------------------------------
# Model lifetime
# --------------------------------------------------------------------------


def load_kokoro_pipeline(
    model_dir: Path, repo_id: str, language_code: str,
) -> tuple[object, object]:
    """Build one ``(KModel, KPipeline)`` pair from provisioned files only.

    Module level and free of provider state so the process-wide cache can key on
    exactly the inputs that change the weights or the runtime behaviour:
    resolved model directory, declared repo id, and the G2P language code
    (Kokoro ships separate British/American G2P graphs).

    Nothing is fetched: KModel is constructed from the local checkpoint and
    config, and ``device='cpu'`` is explicit so a GPU host never silently takes
    the CUDA path and bypasses the worker's admission rules.
    """
    from kokoro import KPipeline
    from kokoro.model import KModel

    model = KModel(repo_id=repo_id, config=str(model_dir / KOKORO_CONFIG),
                   model=str(model_dir / KOKORO_WEIGHTS)).to("cpu").eval()
    pipeline = KPipeline(lang_code=language_code, repo_id=repo_id,
                         model=model, device="cpu")
    return model, pipeline


class _PipelineCache:
    """Process-local cache of initialized Kokoro pipelines.

    A narration job synthesizes one segment at a time, and each segment used to
    build a fresh ``KModel`` + ``KPipeline`` - re-reading ~330 MB of weights and
    re-allocating torch state per sentence. This keeps the initialized pair alive
    for the life of the worker process instead.

    Safety properties:

    * **Single-flight.** A per-key lock means concurrent callers wait for the
      first initialization rather than each building their own copy (which would
      multiply peak RSS by the concurrency factor).
    * **Failure does not poison.** The entry is only published after successful
      construction, so a failed load leaves the cache empty and the next attempt
      retries rather than caching a broken object.
    * **Bounded.** At most ``max_entries`` pipelines are retained, evicted LRU.
      The keys are narrow (model dir, repo, language), so real workloads use one
      or two entries; the bound exists so a pathological input cannot grow it.
    * **No shared mutable generation state.** ``KPipeline`` is reused only as an
      initialized model wrapper; each synthesis call gets its own generator from
      ``pipeline(...)``, which is what carries per-request state. Callers never
      share a generator.
    * **Explicit shutdown.** ``clear()`` drops references so a worker that is
      shutting down (or recycling a model) releases the weights.
    """

    def __init__(self, max_entries: int = 2):
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max_entries = max_entries
        self._entries: OrderedDict[tuple[str, str, str], object] = OrderedDict()
        self._locks: dict[tuple[str, str, str], threading.Lock] = {}
        self._guard = threading.Lock()
        self.initializations = 0  # observed by tests and diagnostics

    def _lock_for(self, key: tuple[str, str, str]) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._locks[key] = lock
            return lock

    def get(self, model_dir: Path, repo_id: str, language_code: str):
        key = (str(model_dir), repo_id, language_code)
        with self._lock_for(key):
            with self._guard:
                cached = self._entries.get(key)
                if cached is not None:
                    self._entries.move_to_end(key)
                    return cached
            _model, pipeline = load_kokoro_pipeline(model_dir, repo_id, language_code)
            with self._guard:
                self.initializations += 1
                self._entries[key] = pipeline
                self._entries.move_to_end(key)
                while len(self._entries) > self._max_entries:
                    self._entries.popitem(last=False)
            return pipeline

    def clear(self) -> None:
        """Drop retained pipelines and their locks, and reset the counter.

        ``initializations`` is diagnostic state for tests and for the worker's
        shutdown log, not a lifetime statistic, so it resets with the cache.
        """
        with self._guard:
            self._entries.clear()
            self._locks.clear()
            self.initializations = 0

    def __len__(self) -> int:
        return len(self._entries)


KOKORO_PIPELINES = _PipelineCache()

CATALOG_SCHEMA_VERSION = 1


class SpeechError(ValueError):
    """Structured, redacted synthesis failure.

    ``code`` is a stable machine-readable identifier (``tts_<provider>_<reason>``)
    so the API, the UI, and the tests can react without parsing prose. The
    message is the code: no provider payload, credential, or script text is ever
    embedded.
    """

    EXIT_CODE = 1

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------
# Request / result contract
# --------------------------------------------------------------------------


class PronunciationEdit(BaseModel):
    """Owner-approved pronunciation adjustment for one term.

    Substitution happens at synthesis time only, on a copy of the text; the
    approved script revision on disk is untouched.
    """

    model_config = ConfigDict(extra="forbid")
    term: str = Field(min_length=1, max_length=64)
    said_as: str = Field(min_length=1, max_length=64)

    @field_validator("term", "said_as")
    @classmethod
    def _single_line(cls, value: str) -> str:
        if not value.strip() or any(char in value for char in "\r\n\t"):
            raise ValueError("Pronunciation values must be single-line, non-blank text.")
        return value.strip()


class SpeechRequest(BaseModel):
    """One synthesis request, already resolved against the provider catalog."""

    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=128)
    model_revision: str = Field(default="", max_length=128)
    voice: str = Field(min_length=1, max_length=64)
    language: Literal["en"] = "en"
    rate: int = Field(default=160, strict=True, ge=100, le=220)
    expressiveness: float | None = Field(default=None, ge=0.0, le=1.0)
    pronunciation: list[PronunciationEdit] = Field(default_factory=list, max_length=32)
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0, le=600)
    text: str = Field(min_length=1, max_length=1000)
    spoken_text: str = Field(min_length=1, max_length=1000)
    # Opaque, provider-specific resolution data the adapter needs (for example a
    # verified checkpoint path). Never a credential.
    resources: dict = Field(default_factory=dict)

    # The approved script is immutable: only substitutions that appear in
    # ``pronunciation`` may change the rendered words, and the resulting text
    # must still be derived from the approved text.
    def applied_substitutions(self) -> list[dict]:
        source = self.text
        result = self.spoken_text
        for edit in self.pronunciation:
            source = source.replace(edit.term, edit.said_as)
        if source != result:
            raise SpeechError("tts_script_text_mutated")
        return [{"term": edit.term, "said_as": edit.said_as} for edit in self.pronunciation]


class SpeechResult(BaseModel):
    """Generated audio plus the evidence needed to reproduce and audit it."""

    path: Path
    duration_seconds: float
    sample_rate: int
    audio_format: Literal["wav"] = "wav"
    channels: Literal[1] = 1
    provenance: dict


def apply_pronunciation(text: str, pronunciation: list[PronunciationEdit]) -> str:
    spoken = text
    for edit in pronunciation:
        spoken = spoken.replace(edit.term, edit.said_as)
    return spoken


def chunk_text(text: str, limit: int) -> list[str]:
    """Split on sentence boundaries, hard-wrap only when one sentence is too long.

    Chunking is a transport concern (hosted APIs cap request size); it is not
    allowed to reorder, drop, or reword text.
    """
    if limit < 1:
        raise SpeechError("tts_chunk_limit_invalid")
    sentences = [item for item in re.split(r"(?<=[.!?])\s+", text.strip()) if item]
    chunks: list[str] = []
    for sentence in sentences:
        if len(sentence) <= limit:
            chunks.append(sentence)
            continue
        words = sentence.split()
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) > limit and current:
                chunks.append(current)
                current = word
            else:
                current = candidate
        if current:
            chunks.append(current)
    if " ".join(chunks) != " ".join(text.split()).strip() or not chunks:
        raise SpeechError("tts_chunk_text_lost")
    if any(len(chunk) > limit for chunk in chunks):
        raise SpeechError("tts_chunk_too_long")
    return chunks


def kokoro_split_text(text: str, limit: int = KOKORO_MAX_SEGMENT_CHARS) -> str:
    """Insert segment boundaries so no generator step is unboundedly long.

    Kokoro applies ``split_pattern`` greedily, so a paragraph with no sentence
    punctuation still becomes one long step and the cancellation hook cannot run
    inside it. This rewrites the text so that every segment is at most ``limit``
    characters, preferring, in order:

      1. existing sentence ends (``.``, ``!``, ``?``)
      2. clause punctuation (``;``, ``:``, ``,``)
      3. a whitespace boundary

    A newline is inserted at each chosen boundary, which is a separator the G2P
    already treats as a pause. The words themselves are never altered,
    reordered or dropped - only explicit separators are added, so the spoken
    content and its provenance are unchanged.
    """
    if limit < 1:
        raise SpeechError("tts_kokoro_split_limit_invalid")
    if len(text) <= limit:
        return text

    pieces: list[str] = []
    start = 0
    length = len(text)
    while length - start > limit:
        window = text[start:start + limit]
        cut = -1
        for pattern in (r"[.!?]+\s+", r"[;:,]\s+", r"\s+"):
            found = [match.end() for match in re.finditer(pattern, window)]
            if found:
                cut = found[-1]
                break
        if cut == -1:
            # An exact-limit token may end here, but never split inside a word.
            if not text[start + limit].isspace():
                raise SpeechError("tts_chunk_too_long")
            cut = limit
        pieces.append(text[start:start + cut].strip())
        start += cut
        while start < length and text[start].isspace():
            start += 1
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return "\n".join(part for part in pieces if part)


def words_per_minute(rate: int, native_wpm: float) -> float:
    """Translate the operator's words/minute request into a provider speed factor.

    ``rate`` is the long-standing narration control (default 160 wpm); each
    provider declares the speaking rate its default voice already has, so the
    same request means the same pace across engines.
    """
    if native_wpm <= 0:
        raise SpeechError("tts_native_rate_invalid")
    if not 100 <= rate <= 220:
        raise SpeechError("tts_rate_out_of_range")
    return round(rate / native_wpm, 4)


# --------------------------------------------------------------------------
# Catalog
# --------------------------------------------------------------------------


class VoiceDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    label: str
    accent: str
    gender: Literal["female", "male", "unknown"] = "unknown"
    grade: str = ""
    traits: list[str] = Field(default_factory=list)
    # Suggested instructional profile; it is a recommendation, not a claim that
    # the model offers a distinct "style" (it does not).
    presets: list[str] = Field(default_factory=list)


class ProviderDefinition(BaseModel):
    """Everything the UI needs, resolved so unsupported controls are never offered."""

    model_config = ConfigDict(extra="forbid")
    id: str
    label: str
    description: str
    kind: Literal["local", "hosted"]
    model: str
    model_revision: str = ""
    license: str = ""
    status: Literal["ready", "unavailable", "disabled"]
    reason: str = ""
    audio_sample_rate: int
    audio_output_format: Literal["wav"] = "wav"
    voices: list[VoiceDefinition] = Field(default_factory=list)
    supports_rate: bool = True
    rate_range: list[int] = Field(default_factory=lambda: [100, 220])
    supports_expressiveness: bool = False
    expressiveness_label: str = ""
    supports_pronunciation: bool = True
    supports_cloning: bool = False
    requires_consent_for_egress: bool = False
    requires_credential: bool = False
    estimated_cost_per_1k_chars_usd: float | None = None
    # GPU/CPU need so the UI can say what admission a render implies.
    admission: Literal["none", "lease", "gpu"] = "none"


class VoiceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = CATALOG_SCHEMA_VERSION
    providers: list[ProviderDefinition]
    presets: list[dict]
    default_provider: str
    default_voice: str
    legacy_provider: str = "espeak_ng"
    # Resolution data the narration renderer hands to an adapter. It is not a
    # secret and it is not operator input.
    kokoro_repo_id: str = "hexgrad/Kokoro-82M"
    replication: "ReplicationProbe | None" = None
    warnings: list[str] = Field(default_factory=list)


# Kept as an explicit alias for callers that still pass the original voice ids.
ESPEAK_VOICE_ALIASES = {"en-us": "en-us", "en-gb": "en-gb"}


def espeak_voices() -> list[VoiceDefinition]:
    return [
        VoiceDefinition(id="en-us", label="English (US) - eSpeak NG", accent="en-US",
                        gender="unknown", grade="basic",
                        presets=["accessibility"]),
        VoiceDefinition(id="en-gb", label="English (UK) - eSpeak NG", accent="en-GB",
                        gender="unknown", grade="basic",
                        presets=["accessibility"]),
    ]


# Grades are the upstream Kokoro VOICES.md estimates ("quality and quantity of
# training data"), quoted so the UI never presents an untested voice as equal to
# a well-trained one. They are *model author* estimates, not OJU measurements.
KOKORO_AMERICAN = [
    ("af_heart", "Female", "A", ["heart"]),
    ("af_bella", "Female", "A-", ["expressive"]),
    ("af_nicole", "Female", "B-", ["headphones"]),
    ("af_sarah", "Female", "C+", []),
    ("am_fenrir", "Male", "C+", []),
    ("am_michael", "Male", "C+", []),
    ("am_puck", "Male", "C+", []),
]
KOKORO_BRITISH = [
    ("bf_emma", "Female", "B-", []),
    ("bm_fable", "Male", "C", []),
    ("bm_george", "Male", "C", []),
]
KOKORO_PRESETS = {
    "af_heart": ["instructor", "calm"],
    "af_bella": ["instructor", "conversational"],
    "af_nicole": ["accessibility"],
    "bf_emma": ["calm", "accessibility"],
    "bm_fable": ["conversational"],
    "bm_george": ["technical"],
}


def kokoro_voices() -> list[VoiceDefinition]:
    result = []
    for voice, gender, grade, traits in KOKORO_AMERICAN:
        result.append(VoiceDefinition(
            id=voice, label=f"Kokoro {voice}", accent="en-US",
            gender="female" if gender == "Female" else "male", grade=grade, traits=traits,
            presets=KOKORO_PRESETS.get(voice, []),
        ))
    for voice, gender, grade, traits in KOKORO_BRITISH:
        result.append(VoiceDefinition(
            id=voice, label=f"Kokoro {voice}", accent="en-GB",
            gender="female" if gender == "Female" else "male", grade=grade, traits=traits,
            presets=KOKORO_PRESETS.get(voice, []),
        ))
    return result


CHATTERBOX_VOICES = [
    VoiceDefinition(id="default", label="Chatterbox default voice", accent="en-US",
                    gender="unknown", presets=["conversational"]),
]
CHATTERBOX_REFERENCE_VOICE_ID = "reference_clone"


ELEVENLABS_VOICES = [
    VoiceDefinition(id="aria", label="Aria (hosted)", accent="en-US", gender="female",
                    presets=["instructor"]),
    VoiceDefinition(id="roger", label="Roger (hosted)", accent="en-US", gender="male",
                    presets=["technical"]),
    VoiceDefinition(id="sarah", label="Sarah (hosted)", accent="en-US", gender="female",
                    presets=["calm"]),
]


INSTRUCTIONAL_PRESETS = [
    {
        "id": "instructor",
        "label": "Professional instructor",
        "description": "Measured pace, clear enunciation, neutral emphasis.",
        "controls": {"rate": 165, "expressiveness": None},
    },
    {
        "id": "technical",
        "label": "Friendly technical trainer",
        "description": "Slightly quicker, natural pauses, crisp acronyms.",
        "controls": {"rate": 180, "expressiveness": None},
        "pronunciation_examples": [
            {"term": "Entra", "said_as": "Entra"},
            {"term": "OAuth", "said_as": "O auth"},
        ],
    },
    {
        "id": "calm",
        "label": "Calm explanatory narrator",
        "description": "Deliberate, low emphasis, generous spacing.",
        "controls": {"rate": 145, "expressiveness": None},
    },
    {
        "id": "conversational",
        "label": "Conversational walkthrough",
        "description": "Natural, lighter delivery for step-by-step demos.",
        "controls": {"rate": 170, "expressiveness": 0.5},
    },
    {
        "id": "accessibility",
        "label": "Clear accessibility-focused narrator",
        "description": "Slow, evenly paced, every label spelled out.",
        "controls": {"rate": 130, "expressiveness": None},
    },
]

# --------------------------------------------------------------------------
# Small shared helpers
# --------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _ffmpeg_bin(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise SpeechError("tts_ffmpeg_unavailable")
    return found


def _run_ffmpeg(args: list[str], check: Callable[[], None], timeout: float) -> None:
    # Deferred import: narration.py imports this module, so the module-level
    # dependency is one-way and the bounded runner stays single-sourced.
    from . import narration

    narration.run(args, check, int(math.ceil(min(timeout, 600))))


def _convert_to_narration_wav(
    source: Path, output: Path, check: Callable[[], None], timeout: float,
) -> None:
    """Decode/convert any provider audio into the single narration container."""
    _run_ffmpeg([
        _ffmpeg_bin("ffmpeg"), "-nostdin", "-v", "error", "-i", str(source),
        "-ac", "1", "-ar", str(NARRATION_SAMPLE_RATE), "-c:a", "pcm_s16le",
        "-y", str(output),
    ], check, timeout)


def _measure(path: Path, check: Callable[[], None]) -> tuple[float, int]:
    from . import narration

    info = narration.probe(path, check)
    audio = next((item for item in info.get("streams", [])
                  if item.get("codec_type") == "audio"), None)
    if audio is None:
        raise SpeechError("tts_output_has_no_audio")
    seconds = float(info.get("format", {}).get("duration") or 0)
    if not math.isfinite(seconds) or seconds <= 0:
        raise SpeechError("tts_output_duration_invalid")
    if seconds > MAX_UTTERANCE_SECONDS:
        raise SpeechError("tts_output_too_long")
    return seconds, int(audio.get("sample_rate") or 0)


def _validate_audio(path: Path, check: Callable[[], None]) -> None:
    """Reject truncated/silent/non-WAV provider output before it reaches the mux."""
    from . import narration

    seconds, rate = _measure(path, check)
    if path.stat().st_size < 44 or seconds <= 0:
        raise SpeechError("tts_output_corrupt")
    # A non-silent floor: a decoder that produced only silence would still pass
    # the duration check and then be burned into the final video.
    stats = narration.run([
        _ffmpeg_bin("ffmpeg"), "-nostdin", "-v", "info", "-i", str(path),
        "-af", "volumedetect", "-f", "null", "-",
    ], check, 60, capture_stderr=True)
    stderr = stats[1] if isinstance(stats, tuple) else b""
    match = re.search(rb"mean_volume:\s*(-?\d+(?:\.\d+)?) dB", stderr)
    if not match:
        raise SpeechError("tts_output_volume_unmeasured")
    if float(match.group(1)) < -60.0:
        raise SpeechError("tts_output_silent")
    del rate


def _normalise_wav(output: Path, record: Path, check: Callable[[], None]) -> None:
    """Apply the same loudness target the narration mix uses (loudnorm I=-16)."""
    _run_ffmpeg([
        _ffmpeg_bin("ffmpeg"), "-nostdin", "-v", "error", "-i", str(record),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(NARRATION_SAMPLE_RATE),
        "-ac", "1", "-c:a", "pcm_s16le", "-y", str(output),
    ], check, 120)


# --------------------------------------------------------------------------
# Provider adapters
# --------------------------------------------------------------------------


class SpeechProvider:
    """The smallest interface every engine implements."""

    id: str
    definition: ProviderDefinition

    def status(self) -> tuple[str, str]:
        raise NotImplementedError

    def synthesize(self, request: SpeechRequest, directory: Path,
                   check: Callable[[], None]) -> Path:
        """Return a WAV file at ``NARRATION_SAMPLE_RATE``/mono in ``directory``."""
        raise NotImplementedError

    # --- shared plumbing --------------------------------------------------
    def _finalise(self, raw: Path, directory: Path, check: Callable[[], None]) -> Path:
        """Convert to the narration container and reject unusable output.

        Loudness is normalised once, over the assembled timeline, in
        ``narration.synthesize``. Normalising each segment here would make the
        level jump between sentences, which is exactly the inconsistency this
        upgrade is meant to remove.
        """
        converted = directory / "speech.wav"
        _convert_to_narration_wav(raw, converted, check, DEFAULT_TIMEOUT_SECONDS)
        _validate_audio(converted, check)
        return converted


class ESpeakNGProvider(SpeechProvider):
    """Legacy, explicit opt-in. Robotic by design; never presented as natural."""

    id = "espeak_ng"

    def __init__(self, state_dir: Path | None = None):
        self.state_dir = state_dir

    @property
    def definition(self) -> ProviderDefinition:
        status, reason = self.status()
        return ProviderDefinition(
            id=self.id, label="eSpeak NG (legacy, basic quality)",
            description=(
                "Formant synthesiser bundled with the worker. Offline, tiny, and "
                "audibly robotic - retained as the explicit legacy fallback only."
            ),
            kind="local", model="espeak-ng", model_revision=_espeak_version(),
            license="GPL-3.0-or-later", status=status, reason=reason,
            audio_sample_rate=NARRATION_SAMPLE_RATE, voices=espeak_voices(),
            supports_rate=True, rate_range=[100, 220],
            supports_expressiveness=False, supports_pronunciation=True,
            supports_cloning=False, admission="none",
        )

    def status(self) -> tuple[str, str]:
        if shutil.which("espeak-ng"):
            return "ready", ""
        return "unavailable", "tts_espeak_runtime_missing"

    def synthesize(self, request: SpeechRequest, directory: Path,
                   check: Callable[[], None]) -> Path:
        from . import narration

        if request.provider != self.id:
            raise SpeechError("tts_provider_mismatch")
        if request.voice not in ESPEAK_VOICE_ALIASES:
            raise SpeechError("tts_voice_unknown")
        if request.expressiveness is not None:
            raise SpeechError("tts_control_unsupported:expressiveness")
        if not shutil.which("espeak-ng"):
            raise SpeechError("tts_espeak_runtime_missing")
        text_file = directory / "text.txt"
        text_file.write_text(request.spoken_text, encoding="utf-8")
        raw = directory / "raw.wav"
        narration.run(["espeak-ng", "-v", request.voice, "-s", str(request.rate),
                       "-f", str(text_file), "-w", str(raw)], check, 30)
        return self._finalise(raw, directory, check)


def _espeak_version() -> str:
    binary = shutil.which("espeak-ng")
    if not binary:
        return ""
    from . import narration

    try:
        output = narration.run([binary, "--version"], lambda: None, 10)
        return output.decode("utf-8", "replace").splitlines()[0].strip()
    except Exception:  # pragma: no cover - version probe is best effort
        return ""


class KokoroProvider(SpeechProvider):
    """Kokoro-82M (Apache-2.0) via the ``kokoro`` package.

    CPU-only by default: the 82M model runs in a few hundred MB and does not
    need the GPU lease. The model is loaded from an owner-provisioned
    directory; nothing is fetched from the network or the HF hub here.
    """

    id = "kokoro"

    def __init__(self, model_dir: str | Path | None = None, native_wpm: float = 165.0,
                 delegated: bool = False):
        self.model_dir = Path(model_dir) if model_dir else None
        self.native_wpm = native_wpm
        self.delegated = delegated

    @property
    def definition(self) -> ProviderDefinition:
        status, reason = self.status()
        return ProviderDefinition(
            id=self.id, label="Kokoro-82M (local neural)",
            description=(
                "Open-weight neural TTS, 82M parameters, Apache-2.0. Runs on CPU "
                "well within the narration worker's budget. English voices are "
                "G2P-driven (misaki); espeak-ng remains a dependency for OOD words."
            ),
            kind="local", model="hexgrad/Kokoro-82M", model_revision=self._revision(),
            license="Apache-2.0", status=status, reason=reason,
            audio_sample_rate=NARRATION_SAMPLE_RATE, voices=self.available_voices(),
            supports_rate=True, rate_range=[100, 220],
            supports_expressiveness=False, supports_pronunciation=True,
            supports_cloning=False, admission="none",
        )

    def acquired_voices(self) -> list[str]:
        """Voice ids whose pack is on disk, for diagnostics and audition tooling."""
        return [voice.id for voice in kokoro_voices() if self.voice_file(voice.id) is not None]

    def _model_file(self) -> Path | None:
        """The checkpoint, but only once the whole offline layout is present.

        Checkpoint + config is what ``KModel`` needs; a directory holding only
        the ``.pth`` is an incomplete acquisition, not a usable model, and must
        not be reported as ready.
        """
        if self.model_dir is None:
            return None
        weights = self.model_dir / KOKORO_WEIGHTS
        config = self.model_dir / KOKORO_CONFIG
        if weights.is_file() and config.is_file():
            return weights
        return None

    def voice_file(self, voice: str) -> Path | None:
        """Absolute path of a provisioned voice pack, or None if not acquired."""
        if self.model_dir is None:
            return None
        candidate = self.model_dir / KOKORO_VOICES / f"{voice}.pt"
        return candidate if candidate.is_file() else None

    def available_voices(self) -> list[VoiceDefinition]:
        """Declared voices, with knocked-out ones dropped where it is provable.

        A voice whose pack is missing on a provisioned directory would only fail
        later, after a job and a dispatch. But absence is only conclusive when the
        runtime *can* load the model: the API image carries no neural runtime, so
        a model that loads here must load there too. Without the runtime nothing
        can be checked, so declaring nothing would hide a working voice from the
        UI; the render path still refuses an unacquired voice explicitly.
        """
        declared = kokoro_voices()
        if self.model_dir is None:
            return declared
        if self.status()[0] != "ready":
            return declared
        if self.delegated:
            # No runtime here to prove a pack loads; the render path refuses an
            # unacquired voice with ``tts_kokoro_voice_missing``.
            return declared
        return [voice for voice in declared if self.voice_file(voice.id) is not None]

    def _revision(self) -> str:
        """Revision recorded at acquisition time, or empty when unrecorded."""
        if self.model_dir is None:
            return ""
        manifest = self.model_dir / KOKORO_MANIFEST
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        revision = data.get("revision") if isinstance(data, dict) else None
        return revision if isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{7,64}", revision) else ""

    def status(self) -> tuple[str, str]:
        if self.model_dir is None:
            return "unavailable", "tts_kokoro_model_missing"
        if self._model_file() is None:
            return "unavailable", "tts_kokoro_model_missing"
        if not self.acquired_voices():
            # Weights without any voice pack is a half-acquired model: a render
            # could not produce a single sentence, so say so up front.
            return "unavailable", "tts_kokoro_voice_missing"
        if self.delegated:
            # Validation-only process (the API): provisioning is the whole
            # question here, and the worker proves the runtime by synthesizing.
            return "ready", ""
        try:
            import kokoro  # noqa: F401
        except Exception:
            return "unavailable", "tts_kokoro_runtime_missing"
        return "ready", ""

    def synthesize(self, request: SpeechRequest, directory: Path,
                   check: Callable[[], None]) -> Path:
        if request.provider != self.id:
            raise SpeechError("tts_provider_mismatch")
        if request.voice not in {voice.id for voice in kokoro_voices()}:
            raise SpeechError("tts_voice_unknown")
        if request.expressiveness is not None:
            raise SpeechError("tts_control_unsupported:expressiveness")
        status, reason = self.status()
        if status != "ready":
            raise SpeechError(reason)
        if self.delegated:
            # This process cannot synthesize; it only validated the selection.
            raise SpeechError("tts_kokoro_synthesis_not_local")
        voice_file = self.voice_file(request.voice)
        if voice_file is None:
            # Provisioned weights without the requested voice: refuse rather
            # than let the upstream library fetch the pack from the Hub.
            raise SpeechError("tts_kokoro_voice_missing")
        # Kokoro's own language-code convention (misaki G2P language).
        language_code = "b" if kokoro_accent(request.voice) == "en-GB" else "a"
        speed = words_per_minute(request.rate, self.native_wpm)
        import numpy
        import soundfile

        model_file = self._model_file()
        assert model_file is not None  # status() proved it exists
        try:
            # Reuse the initialized pipeline for this process. The cache keys on
            # (model dir, repo id, language code), so switching voice inside the
            # same language does NOT reload the weights - only the per-request
            # voice pack passed to ``pipeline(...)`` changes.
            pipeline = KOKORO_PIPELINES.get(
                self.model_dir, request.model, language_code)
        except SpeechError:
            raise
        except Exception as exc:  # pragma: no cover - mirrors the upstream load path
            raise SpeechError("tts_kokoro_load_failed") from exc
        buffers = []
        # Bound every generator step before it reaches the pipeline, so a
        # paragraph with no punctuation cannot become one uninterruptible step.
        # The rewrite only adds separators; words and order are unchanged.
        bounded_text = kokoro_split_text(request.spoken_text)
        # ``check()`` is the caller's cancellation hook and sits outside the
        # model-error boundary below, so whatever it raises (job cancellation,
        # heartbeat failure) propagates unchanged and is never re-labelled as a
        # generation failure.
        try:
            # One generator step per segment, so the cancellation hook runs
            # between segments rather than only once before the whole text.
            results = pipeline(bounded_text, voice=str(voice_file), speed=speed,
                               split_pattern=KOKORO_SPLIT_PATTERN)
        except Exception as exc:
            raise SpeechError("tts_kokoro_generation_failed") from exc
        while True:
            check()
            try:
                _graphemes, _phonemes, audio = next(results)
            except StopIteration:
                break
            except Exception as exc:
                raise SpeechError("tts_kokoro_generation_failed") from exc
            if audio is not None:
                buffers.append(audio)
        if not buffers:
            raise SpeechError("tts_kokoro_empty_output")
        raw = directory / "raw.wav"
        soundfile.write(str(raw), numpy.concatenate(buffers), KOKORO_SAMPLE_RATE,
                        subtype="PCM_16")
        return self._finalise(raw, directory, check)


def kokoro_accent(voice: str) -> str:
    return "en-GB" if voice.startswith("b") else "en-US"


class ChatterboxProvider(SpeechProvider):
    """Chatterbox (MIT) - torch-based, GPU-preferred.

    Registered as a *secondary local option*: it needs torch + CUDA to be
    practical and its factory API is not stable, so it stays unavailable unless
    the owner installs it deliberately. Voice cloning is disabled; the
    ``reference_clone`` voice is exposed in the catalog but never as selectable.
    """

    id = "chatterbox"

    def __init__(self, model_dir: str | Path | None = None):
        self.model_dir = Path(model_dir) if model_dir else None

    @property
    def definition(self) -> ProviderDefinition:
        status, reason = self.status()
        return ProviderDefinition(
            id=self.id, label="Chatterbox (local neural, GPU)",
            description=(
                "Resemble AI's MIT-licensed expressive TTS. Requires torch and a "
                "CUDA-capable GPU for acceptable latency; zero-shot cloning is "
                "supported upstream but disabled here (owner consent required)."
            ),
            kind="local", model="resemble-ai/chatterbox", model_revision="",
            license="MIT", status=status, reason=reason,
            audio_sample_rate=NARRATION_SAMPLE_RATE, voices=CHATTERBOX_VOICES,
            supports_rate=True, rate_range=[100, 220],
            supports_expressiveness=True, expressiveness_label="Exaggeration",
            supports_pronunciation=True, supports_cloning=True, admission="gpu",
        )

    def status(self) -> tuple[str, str]:
        try:
            import chatterbox  # noqa: F401
        except Exception:
            return "unavailable", "tts_chatterbox_runtime_missing"
        try:
            import torch
        except Exception:
            return "unavailable", "tts_chatterbox_torch_missing"
        if not torch.cuda.is_available():
            return "unavailable", "tts_chatterbox_gpu_missing"
        if self.model_dir is None or not self.model_dir.is_dir():
            return "unavailable", "tts_chatterbox_model_missing"
        return "ready", ""

    def synthesize(self, request: SpeechRequest, directory: Path,
                   check: Callable[[], None]) -> Path:
        if request.provider != self.id:
            raise SpeechError("tts_provider_mismatch")
        if request.voice == CHATTERBOX_REFERENCE_VOICE_ID:
            raise SpeechError("tts_cloning_disabled")
        if request.voice != "default":
            raise SpeechError("tts_voice_unknown")
        status, reason = self.status()
        if status != "ready":
            raise SpeechError(reason)
        raise SpeechError("tts_chatterbox_adapter_not_qualified")


class ElevenLabsProvider(SpeechProvider):
    """Optional hosted provider. Disabled unless explicitly configured.

    Guardrails: enabled flag, credential from configuration, a per-run consent
    flag that the owner must set outside the API (never a request field), a
    bounded text budget, and exact-once egress - a failed request is reported,
    never retried automatically and never silently replaced by a local voice.
    """

    id = "elevenlabs"

    def __init__(self, enabled: bool, api_key: str, model: str = "eleven_multilingual_v2",
                 base_url: str = "https://api.elevenlabs.io", region: str = "",
                 consent_token: str = "", monthly_char_budget: int = 10000,
                 consumed_chars: int = 0, timeout_seconds: float = 60.0):
        self.enabled = enabled
        self._api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.region = region
        self.consent_token = consent_token
        self.monthly_char_budget = monthly_char_budget
        self.consumed_chars = consumed_chars
        self.timeout_seconds = timeout_seconds

    @property
    def definition(self) -> ProviderDefinition:
        status, reason = self.status()
        return ProviderDefinition(
            id=self.id, label="ElevenLabs (hosted, optional)",
            description=(
                "Hosted neural TTS. Script text leaves this host and is billed per "
                "character. Requires an owner-provided API key and an explicit "
                "per-narration egress consent."
            ),
            kind="hosted", model=self.model, model_revision="",
            license="Commercial / provider terms", status=status, reason=reason,
            audio_sample_rate=NARRATION_SAMPLE_RATE, voices=ELEVENLABS_VOICES,
            supports_rate=True, rate_range=[100, 220],
            supports_expressiveness=False, supports_pronunciation=True,
            supports_cloning=False, requires_consent_for_egress=True,
            requires_credential=True, admission="none",
        )

    def status(self) -> tuple[str, str]:
        if not self.enabled:
            return "disabled", "tts_elevenlabs_disabled"
        if not self._api_key:
            return "disabled", "tts_elevenlabs_credential_missing"
        if self.monthly_char_budget - self.consumed_chars <= 0:
            return "disabled", "tts_elevenlabs_budget_exhausted"
        return "ready", ""

    def _endpoint(self) -> str:
        return f"{self.base_url}/v1/text-to-speech"

    def synthesize(self, request: SpeechRequest, directory: Path,
                   check: Callable[[], None]) -> Path:
        if request.provider != self.id:
            raise SpeechError("tts_provider_mismatch")
        if request.voice not in {voice.id for voice in ELEVENLABS_VOICES}:
            raise SpeechError("tts_voice_unknown")
        status, reason = self.status()
        if status != "ready":
            raise SpeechError(reason)
        if not self.consent_token:
            # Documented before any text is assembled: no request is built and
            # nothing leaves the process.
            raise SpeechError("tts_elevenlabs_consent_required")
        chunks = chunk_text(request.spoken_text, HOSTED_MAX_TEXT_CHARS)
        total = sum(len(chunk) for chunk in chunks)
        if self.consumed_chars + total > self.monthly_char_budget:
            raise SpeechError("tts_elevenlabs_budget_exceeded")
        import httpx

        headers = {"xi-api-key": self._api_key, "Content-Type": "application/json",
                   "Accept": "audio/mpeg"}
        if self.region:
            headers["x-region"] = self.region
        outputs: list[Path] = []
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for index, chunk in enumerate(chunks):
                check()
                response = client.post(
                    f"{self._endpoint()}/{request.voice}",
                    params={"output_format": "mp3_44100_128"},
                    headers=headers,
                    json={"text": chunk, "model_id": self.model},
                )
                # 401 is the credential; 429/5xx are transient provider states. All
                # of them fail closed - there is no retry and no fallback.
                if response.status_code == 401:
                    raise SpeechError("tts_elevenlabs_auth_failed")
                if response.status_code == 429:
                    raise SpeechError("tts_elevenlabs_rate_limited")
                if response.status_code >= 400:
                    raise SpeechError(f"tts_elevenlabs_http_{response.status_code}")
                if not response.content:
                    raise SpeechError("tts_elevenlabs_empty_response")
                target = directory / f"part-{index}.mp3"
                target.write_bytes(response.content)
                outputs.append(target)
        self.consumed_chars += total
        # Concatenate the per-chunk MP3s then reuse the single finaliser.
        raw = directory / "raw.wav"
        listing = directory / "parts.txt"
        listing.write_text("\n".join(f"file '{item.name}'" for item in outputs) + "\n",
                           encoding="ascii")
        _run_ffmpeg([
            _ffmpeg_bin("ffmpeg"), "-nostdin", "-v", "error", "-f", "concat",
            "-safe", "1", "-i", str(listing), "-ac", "1",
            "-ar", str(NARRATION_SAMPLE_RATE), "-c:a", "pcm_s16le", "-y", str(raw),
        ], check, self.timeout_seconds)
        return self._finalise(raw, directory, check)


class ReplicationProbe(BaseModel):
    """Two-sample determinism check for a (provider, voice, text).

    Produced by the offline audition script, not on the render path: running a
    sample twice is cheap during audition but must not double every render.
    """

    model_config = ConfigDict(extra="forbid")
    provider: str
    voice: str
    sample_sha256: list[str]
    identical: bool


# --------------------------------------------------------------------------
# Runtime wiring
# --------------------------------------------------------------------------


@dataclass
class ProviderConfig:
    """Configured (not yet probed) provider settings for one process."""

    kokoro_model_dir: str = ""
    kokoro_repo_id: str = ""
    kokoro_native_wpm: float = 165.0
    # True in a process that only *validates* a selection and never synthesizes
    # (the API). Synthesis runs on the render worker, which has the runtime; the
    # API has the provisioned directory but not the neural stack. Without this,
    # the API would report a working voice as unavailable and refuse every
    # kokoro render with a 422 before the worker ever saw it.
    kokoro_delegated: bool = False
    chatterbox_model_dir: str = ""
    elevenlabs_enabled: bool = False
    elevenlabs_api_key: str = ""
    elevenlabs_model: str = "eleven_multilingual_v2"
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_region: str = ""
    elevenlabs_consent_token: str = ""
    elevenlabs_monthly_char_budget: int = 10000
    elevenlabs_consumed_chars: int = 0
    elevenlabs_timeout_seconds: float = 60.0
    default_provider: str = "espeak_ng"
    default_voice: str = "en-us"
    configured: bool = True  # False => fall back to explicit env variables


def config_from_settings(configured: bool = True) -> ProviderConfig:
    values = {}
    if configured:
        from .config import get_settings

        settings = get_settings()
        values = {
            "kokoro_model_dir": settings.tts_kokoro_model_dir,
            "kokoro_repo_id": settings.tts_kokoro_repo_id,
            "kokoro_native_wpm": settings.tts_kokoro_native_wpm,
            "kokoro_delegated": settings.tts_kokoro_delegated,
            "chatterbox_model_dir": settings.tts_chatterbox_model_dir,
            "elevenlabs_enabled": settings.tts_elevenlabs_enabled,
            "elevenlabs_api_key": settings.tts_elevenlabs_api_key,
            "elevenlabs_model": settings.tts_elevenlabs_model,
            "elevenlabs_base_url": settings.tts_elevenlabs_base_url,
            "elevenlabs_region": settings.tts_elevenlabs_region,
            "elevenlabs_consent_token": settings.tts_elevenlabs_consent_token,
            "elevenlabs_monthly_char_budget": settings.tts_elevenlabs_monthly_char_budget,
            "elevenlabs_consumed_chars": settings.tts_elevenlabs_consumed_chars,
            "elevenlabs_timeout_seconds": settings.tts_elevenlabs_timeout_seconds,
            "default_provider": settings.tts_default_provider,
            "default_voice": settings.tts_default_voice,
        }
    return ProviderConfig(**values)


def build_providers(config: ProviderConfig) -> dict[str, SpeechProvider]:
    return {
        "espeak_ng": ESpeakNGProvider(),
        "kokoro": KokoroProvider(config.kokoro_model_dir or None, config.kokoro_native_wpm,
                                  delegated=config.kokoro_delegated),
        "chatterbox": ChatterboxProvider(config.chatterbox_model_dir or None),
        "elevenlabs": ElevenLabsProvider(
            enabled=config.elevenlabs_enabled,
            api_key=config.elevenlabs_api_key,
            model=config.elevenlabs_model,
            base_url=config.elevenlabs_base_url,
            region=config.elevenlabs_region,
            consent_token=config.elevenlabs_consent_token,
            monthly_char_budget=config.elevenlabs_monthly_char_budget,
            consumed_chars=config.elevenlabs_consumed_chars,
            timeout_seconds=config.elevenlabs_timeout_seconds,
        ),
    }


def providers_for(config: ProviderConfig | None = None) -> dict[str, SpeechProvider]:
    return build_providers(config or config_from_settings())


def catalog(config: ProviderConfig | None = None,
            replication: ReplicationProbe | None = None) -> VoiceCatalog:
    """Resolve every provider and its voices, with unsupported controls omitted."""
    config = config or config_from_settings()
    providers = build_providers(config)
    definitions = [providers[pid].definition for pid in PROVIDER_IDS]
    ready = {item.id for item in definitions if item.status == "ready"}
    default_provider = config.default_provider if config.default_provider in ready else ""
    if not default_provider and ready:
        # Deterministic preference for a natural local voice; never espeak.
        for candidate in ("kokoro", "chatterbox", "elevenlabs", "espeak_ng"):
            if candidate in ready:
                default_provider = candidate
                break
    default_voice = ""
    if default_provider:
        voices = {voice.id for voice in providers[default_provider].definition.voices}
        preferred = config.default_voice
        if preferred and (preferred in voices or (
                default_provider == "espeak_ng" and preferred in ESPEAK_VOICE_ALIASES)):
            default_voice = preferred
        elif default_provider == "kokoro" and "af_heart" in voices:
            default_voice = "af_heart"
        else:
            default_voice = next(iter(sorted(voices)), "")
    presets = [dict(item) for item in INSTRUCTIONAL_PRESETS]
    warnings = []
    for item in definitions:
        if item.status == "unavailable":
            warnings.append(f"{item.id}: {item.reason}")
    return VoiceCatalog(
        providers=definitions, presets=presets, default_provider=default_provider,
        default_voice=default_voice, kokoro_repo_id=config.kokoro_repo_id,
        replication=replication, warnings=warnings,
    )


def resolve_selection(catalog_snapshot: VoiceCatalog, provider: str, voice: str) -> ProviderDefinition:
    """Validate a selection against the *resolved* catalog, failing closed."""
    definition = next((item for item in catalog_snapshot.providers if item.id == provider), None)
    if definition is None:
        raise SpeechError("tts_provider_unknown")
    if definition.status != "ready":
        raise SpeechError(definition.reason or f"tts_{provider}_unavailable")
    # The voice must be one this provider actually declares. Accepting anything
    # here would let a stale legacy voice id reach a neural adapter and fail
    # only after a job and a dispatch had already happened.
    if voice not in {item.id for item in definition.voices}:
        raise SpeechError("tts_voice_unknown")
    return definition


def build_request(
    definition: ProviderDefinition, voice: str, text: str, *,
    rate: int, language: str = "en", expressiveness: float | None = None,
    pronunciation: list[PronunciationEdit] | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    resources: dict | None = None,
) -> SpeechRequest:
    """Assemble a request, dropping any control the provider does not expose."""
    if not text.strip():
        raise SpeechError("tts_text_empty")
    if voice not in {item.id for item in definition.voices}:
        raise SpeechError("tts_voice_unknown")
    if language != "en":
        raise SpeechError("tts_language_unsupported")
    if pronunciation and not definition.supports_pronunciation:
        raise SpeechError("tts_control_unsupported:pronunciation")
    if expressiveness is not None and not definition.supports_expressiveness:
        raise SpeechError("tts_control_unsupported:expressiveness")
    if definition.supports_expressiveness and expressiveness is not None:
        if not 0.0 <= expressiveness <= 1.0:
            raise SpeechError("tts_expressiveness_out_of_range")
    low, high = (definition.rate_range + [100, 220])[:2]
    if not low <= rate <= high:
        raise SpeechError("tts_rate_out_of_range")
    edits = list(pronunciation or [])
    request = SpeechRequest(
        provider=definition.id, model=definition.model, model_revision=definition.model_revision,
        voice=voice, language=language, rate=rate,
        expressiveness=expressiveness if definition.supports_expressiveness else None,
        pronunciation=edits, timeout_seconds=timeout_seconds, text=text,
        spoken_text=apply_pronunciation(text, edits), resources=dict(resources or {}),
    )
    request.applied_substitutions()
    return request


def synthesize(request: SpeechRequest, directory: Path,
               check: Callable[[], None],
               config: ProviderConfig | None = None) -> SpeechResult:
    """Synthesize one utterance and return measured audio plus provenance."""
    providers = providers_for(config)
    provider = providers.get(request.provider)
    if provider is None:
        raise SpeechError("tts_provider_unknown")
    status, reason = provider.status()
    if status != "ready":
        raise SpeechError(reason or "tts_provider_unavailable")
    substitutions = request.applied_substitutions()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    check()
    path = provider.synthesize(request, directory, check)
    check()
    seconds, sample_rate = _measure(path, check)
    if sample_rate != NARRATION_SAMPLE_RATE:
        raise SpeechError("tts_output_rate_mismatch")
    definition = provider.definition
    provenance = {
        "provider": definition.id,
        "provider_label": definition.label,
        "model": definition.model,
        "model_revision": definition.model_revision,
        "voice": request.voice,
        "language": request.language,
        "rate_wpm": request.rate,
        "expressiveness": request.expressiveness,
        "pronunciation": substitutions,
        "audio_sample_rate": sample_rate,
        "audio_output_format": "wav",
        "audio_channels": 1,
        "audio_sha256": _sha256(path),
        "audio_bytes": path.stat().st_size,
        "duration_seconds": round(seconds, 3),
        "license": definition.license,
        "kind": definition.kind,
        "text_sha256": hashlib.sha256(request.spoken_text.encode()).hexdigest(),
        "text_chars": len(request.spoken_text),
        "is_legacy_engine": definition.id in LEGACY_PROVIDERS,
    }
    return SpeechResult(
        path=path, duration_seconds=seconds, sample_rate=sample_rate,
        audio_format="wav", channels=1, provenance=provenance,
    )


def sanitize(value: str) -> str:
    """Strip control characters that never belong in provenance or a header."""
    return "".join(char for char in unicodedata.normalize("NFKC", value)
                   if char.isprintable() or char in " \n\t").strip()


def redacted_config(config: ProviderConfig) -> dict:
    """Configuration surface safe to display: presence, never values."""
    return {
        "kokoro_model_dir": config.kokoro_model_dir,
        "kokoro_repo_id": config.kokoro_repo_id,
        "kokoro_native_wpm": config.kokoro_native_wpm,
        "chatterbox_model_dir": config.chatterbox_model_dir,
        "elevenlabs_enabled": config.elevenlabs_enabled,
        "elevenlabs_credential_present": bool(config.elevenlabs_api_key),
        "elevenlabs_model": config.elevenlabs_model,
        "elevenlabs_region": config.elevenlabs_region,
        "elevenlabs_consent_present": bool(config.elevenlabs_consent_token),
        "elevenlabs_monthly_char_budget": config.elevenlabs_monthly_char_budget,
        "elevenlabs_consumed_chars": config.elevenlabs_consumed_chars,
        "default_provider": config.default_provider,
        "default_voice": config.default_voice,
    }


def catalog_digest(snapshot: VoiceCatalog) -> str:
    payload = json.dumps(snapshot.model_dump(mode="json"), sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


# Late binding for the forward reference used by VoiceCatalog.
VoiceCatalog.model_rebuild()

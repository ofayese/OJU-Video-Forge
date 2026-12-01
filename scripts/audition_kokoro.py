"""Generate short, identical-text voice samples through the real speech adapter.

This is an audition tool, not a render: it uses the same provider catalog, the
same ``SpeechRequest`` validation, and the same 22.05 kHz mono finaliser the
worker uses, so what the owner hears is what a render would produce.

It never downloads anything. The model directory must already be provisioned
(``scripts/provision_kokoro.py``) and is read as-is; ``HF_HUB_OFFLINE=1`` makes
any accidental Hub access fail loudly instead of silently fetching.

Usage (from the repository root, with the Kokoro runtime installed):

    python scripts/audition_kokoro.py --model-dir /path/to/kokoro --output out/

Writes one WAV per voice plus ``manifest.json`` with the text, the measured
duration, and the full provenance (model, revision, licence, audio SHA-256).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Must be set before ``kokoro``/``misaki`` are imported by the adapter.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import speech_providers  # noqa: E402
from scripts.tts_audition_text import AUDITION_TEXT, AUDITION_VOICES  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True,
                        help="Provisioned Kokoro directory (weights, config, voices/).")
    parser.add_argument("--output", required=True, help="Directory for samples + manifest.")
    parser.add_argument("--rate", type=int, default=160, help="Words per minute (100-220).")
    parser.add_argument("--voice", action="append", dest="voices",
                        help="Restrict to one or more voice ids (default: all five).")
    parser.add_argument("--repeat", action="store_true",
                        help="Synthesize each voice twice and record whether the bytes match.")
    args = parser.parse_args()

    config = speech_providers.ProviderConfig(
        kokoro_model_dir=args.model_dir, kokoro_repo_id="hexgrad/Kokoro-82M",
        default_provider="kokoro", default_voice="af_heart",
    )
    snapshot = speech_providers.catalog(config)
    kokoro = next(item for item in snapshot.providers if item.id == "kokoro")
    if kokoro.status != "ready":
        print(f"Kokoro is not ready: {kokoro.status} ({kokoro.reason})", file=sys.stderr)
        return 2
    if kokoro.model_revision == "":
        print("Refusing to audition an unrecorded model revision.", file=sys.stderr)
        return 2

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    declared = {voice.id for voice in kokoro.voices}
    voices = args.voices or list(AUDITION_VOICES)
    missing = [voice for voice in voices if voice not in declared]
    if missing:
        print(f"Voices not declared by this model: {', '.join(missing)}", file=sys.stderr)
        return 2

    manifest = {
        "text": AUDITION_TEXT,
        "rate_wpm": args.rate,
        "provider": kokoro.id,
        "model": kokoro.model,
        "model_revision": kokoro.model_revision,
        "license": kokoro.license,
        "samples": [],
        "note": (
            "Audition samples. The owner must listen before any voice is called "
            "natural or chosen as the default narrator."
        ),
    }
    for voice in voices:
        definition = speech_providers.resolve_selection(snapshot, "kokoro", voice)
        request = speech_providers.build_request(definition, voice, AUDITION_TEXT,
                                                 rate=args.rate)
        directory = output / voice
        result = speech_providers.synthesize(request, directory, lambda: None, config)
        target = output / f"{voice}.wav"
        target.write_bytes(result.path.read_bytes())
        entry = {
            "voice": voice,
            "file": target.name,
            "duration_seconds": result.duration_seconds,
            "sample_rate": result.sample_rate,
            "audio_format": result.audio_format,
            "provenance": result.provenance,
        }
        if args.repeat:
            again = speech_providers.synthesize(
                request, directory / "repeat", lambda: None, config)
            first = result.provenance["audio_sha256"]
            second = again.provenance["audio_sha256"]
            entry["replication"] = {"sha256": [first, second], "identical": first == second}
        manifest["samples"].append(entry)
        print(f"{voice}: {result.duration_seconds:.3f}s -> {target}")

    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"manifest: {output / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

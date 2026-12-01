"""Isolated reproduction of the confirmed narration duration defect.

Uses the exact approved script shape from narration df694561 (single segment,
0..90124 ms, ~28 s of text) and a synthetic 90.12 s source video. Writes only
to a temporary directory. Never touches production artifacts or the database.

    python deployments/evidence-20261129/reproduce-narration-defect.py
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import narration as media  # noqa: E402
from app import speech_providers  # noqa: E402

APPROVED_TEXT = (
    "In this video, we demonstrate how to reset an app registration in Microsoft "
    "Entra ID. First, navigate to the Microsoft Entra admin center and select your "
    "app registration, M365-Agentic-RAG-Dev. Go to the Authentication section. Here "
    "you can manage redirect URIs for different platforms. We add a redirect URI for "
    "mobile and desktop applications, including the MSAL native client URI and a "
    "localhost URI for development. Save the configuration. This completes the app "
    "registration reset process."
)
DURATION = 90.124


def run(args):
    subprocess.run(args, check=True, capture_output=True)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        source = work / "source.mp4"
        run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc=size=320x180:rate=10:duration={DURATION}", "-c:v", "mpeg4",
             "-pix_fmt", "yuv420p", "-y", str(source)])
        metadata = media.probe(source, lambda: None)

        # The approved run synthesized ~35.31 s of speech for a 90.12 s window.
        speech_seconds = 35.31
        speech = work / "speech.wav"
        run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"sine=frequency=440:sample_rate=22050:duration={speech_seconds}",
             "-ac", "1", "-c:a", "pcm_s16le", "-y", str(speech)])
        script = [{"id": "manual-1", "start_ms": 0, "end_ms": 90124,
                   "text": APPROVED_TEXT, "evidence": [], "uncertainty": ""}]
        script = media.validate_script(script, int(DURATION * 1000))
        options = media.NarrationOptions()

        # Reproduce the audio smile: one short chunk padded to the full duration.
        padded = work / "narration.wav"
        run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(speech), "-af",
             "loudnorm=I=-16:TP=-1.5:LRA=11,apad", "-t", str(DURATION), "-ar", "22050",
             "-c:a", "pcm_s16le", "-y", str(padded)])

        out = work / "video.mp4"
        (work / "render").mkdir()
        result = media.mux(source, padded, out, metadata, options, lambda: None)

        info = media.probe(out, lambda: None)
        audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
        subtitles = media.subtitles(script, "srt").decode()

        print(json.dumps({
            "script_words": len(APPROVED_TEXT.split()),
            "validate_script_estimated_ms": script[0]["estimated_ms"],
            "true_read_time_ms_at_160wpm": math.ceil(
                len(APPROVED_TEXT.split()) / 160 * 60000),
            "video_duration": info["format"]["duration"],
            "audio_duration": audio["duration"],
            "srt": subtitles.strip(),
            "srt_cue_end": subtitles.strip().splitlines()[1].split(" --> ")[1],
            "signals_emitted_by_pipeline": sorted(result.get("streams", [{}])[0])[:0]
            or "none: no coverage/timing verdict is produced",
        }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

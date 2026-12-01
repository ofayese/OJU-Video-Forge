"""Verify the corrected timing contract in isolation.

Part 1: the approved 90.12 s script with only ~35 s of speech must now FAIL,
        naming the shortfall instead of shipping 55 s of silence.
Part 2: the same script with speech that fills its window must PASS, and the
        generated SRT must end at the measured end of speech, not at 90.124.

Writes only to a temporary directory. No network, no database, no production data.

    python deployments/evidence-20261129/verify-timing-contract.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import narration as media  # noqa: E402

APPROVED_TEXT = (
    "In this video, we demonstrate how to reset an app registration in Microsoft "
    "Entra ID. First, navigate to the Microsoft Entra admin center and select your "
    "app registration, M365-Agentic-RAG-Dev. Go to the Authentication section. Here "
    "you can manage redirect URIs for different platforms. We add a redirect URI for "
    "mobile and desktop applications, including the MSAL native client URI and a "
    "localhost URI for development. Save the configuration. This completes the app "
    "registration reset process."
)
DURATION_MS = 90124


def tone(path: Path, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=440:sample_rate=22050:duration={seconds}",
                    "-ac", "1", "-c:a", "pcm_s16le", "-y", str(path)], check=True,
                   capture_output=True)
    return path


def main() -> int:
    script = media.validate_script([{
        "id": "manual-1", "start_ms": 0, "end_ms": DURATION_MS, "text": APPROVED_TEXT,
    }], DURATION_MS)
    report = {"approved_script_estimated_ms": script[0]["estimated_ms"]}

    # --- Part 1: the incident shape (35.31 s of speech in a 90.12 s window).
    short = [{"segment_id": "manual-1", "start_ms": 0, "end_ms": DURATION_MS,
              "audio_ms": 35310, "text": APPROVED_TEXT}]
    verdict = media.narration_coverage(short, DURATION_MS / 1000)
    report["incident_shape"] = verdict
    report["incident_now_rejected"] = verdict["status"] != media.COVERAGE_COMPLETE

    # --- Part 2: a genuinely complete narration.
    full = [{"segment_id": "manual-1", "start_ms": 0, "end_ms": DURATION_MS,
             "audio_ms": 89000, "text": APPROVED_TEXT}]
    report["complete_shape"] = media.narration_coverage(full, DURATION_MS / 1000)

    # --- Part 3: subtitle timing on real audio.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        audio = tone(work / "speech.wav", 35.31)
        measured = float(media.probe(audio, lambda: None)["format"]["duration"])
        cues = media.subtitles([{"id": "manual-1", "start_ms": 0, "end_ms": DURATION_MS,
                                 "audio_ms": round(measured * 1000),
                                 "text": APPROVED_TEXT}], "srt").decode()
        report["measured_speech_seconds"] = round(measured, 3)
        report["srt_cue_line"] = cues.strip().splitlines()[1]
        report["srt_ends_at_measured_speech"] = "00:00:35,3" in cues
        report["silent_segment_has_no_cue"] = media.subtitles(
            [{"id": "s2", "start_ms": 0, "end_ms": 1000, "text": "", "audio_ms": 0}],
            "srt") == b""

    # --- Part 4: declared silence is honoured, undeclared silence is not.
    report["declared_silence_status"] = media.narration_coverage(
        short, DURATION_MS / 1000, intentional_silence=True)["status"]

    print(json.dumps(report, indent=2))
    ok = (report["incident_now_rejected"]
          and report["complete_shape"]["status"] == media.COVERAGE_COMPLETE
          and report["srt_ends_at_measured_speech"]
          and report["silent_segment_has_no_cue"]
          and report["declared_silence_status"] == media.COVERAGE_COMPLETE)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

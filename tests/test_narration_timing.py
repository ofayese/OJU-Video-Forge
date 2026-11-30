"""Regression tests for the narration timing contract.

These cover the confirmed incident: an approved 90.12 s script produced 35.31 s
of speech followed by 54.8 s of silence, while the SRT described the full 90 s.
Every case is pure in-memory or uses a disposable temporary directory; nothing
here touches the database, the network, or a production artifact.
"""

from __future__ import annotations

import math
import subprocess

import pytest

from app import narration


def have_ffmpeg() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


requires_ffmpeg = pytest.mark.skipif(
    not have_ffmpeg(), reason="FFmpeg/FFprobe are provided by the worker image")

APPROVED_TEXT = (
    "In this video, we demonstrate how to reset an app registration in Microsoft "
    "Entra ID. First, navigate to the Microsoft Entra admin center and select your "
    "app registration, M365-Agentic-RAG-Dev. Go to the Authentication section. Here "
    "you can manage redirect URIs for different platforms. We add a redirect URI for "
    "mobile and desktop applications, including the MSAL native client URI and a "
    "localhost URI for development. Save the configuration. This completes the app "
    "registration reset process."
)
TIMELINE_MS = 90124


def measured(segment_id: str, audio_ms: int, start_ms: int = 0,
             end_ms: int = TIMELINE_MS, text: str = APPROVED_TEXT) -> dict:
    return {"segment_id": segment_id, "start_ms": start_ms, "end_ms": end_ms,
            "audio_ms": audio_ms, "text": text}


# --- the incident ---------------------------------------------------------


def test_short_speech_in_a_long_window_is_a_timing_defect():
    """The exact incident: 35.31 s of speech inside a 90.124 s segment."""
    verdict = narration.narration_coverage(
        [measured("manual-1", 35310)], TIMELINE_MS / 1000)
    assert verdict["status"] == narration.COVERAGE_REVISION_REQUIRED
    assert verdict["reason"] == "unintended_silence"
    assert verdict["spoken_seconds"] == pytest.approx(35.31, abs=0.001)
    assert verdict["silent_seconds"] == pytest.approx(54.814, abs=0.001)
    assert verdict["overall_coverage"] == pytest.approx(0.392, abs=0.001)
    assert verdict["findings"][0]["reason"] == "speech_short_of_window"


def test_a_complete_narration_is_accepted():
    verdict = narration.narration_coverage(
        [measured("manual-1", 89000)], TIMELINE_MS / 1000)
    assert verdict["status"] == narration.COVERAGE_COMPLETE
    assert verdict["findings"] == []


def test_sub_second_rounding_is_not_a_defect():
    """Encoder frame quantisation and rounding must not fail a good render."""
    verdict = narration.narration_coverage(
        [measured("manual-1", 87320)], TIMELINE_MS / 1000)  # 96.9%
    assert verdict["status"] == narration.COVERAGE_COMPLETE


def test_speech_longer_than_its_window_is_a_timing_defect():
    """A take that does not fit its approved window cannot be rendered as-is.

    The segment window *is* the approved timing, so this is always a timing
    decision (revise the window or the text), whichever direction the mismatch
    points. It is never resolved by truncating or accelerating the voice.
    """
    verdict = narration.narration_coverage(
        [measured("manual-1", 95000)], TIMELINE_MS / 1000)
    assert verdict["status"] == narration.COVERAGE_REVISION_REQUIRED
    assert verdict["reason"] == "speech_does_not_fit_window"
    assert verdict["findings"][0]["reason"] == "speech_overruns_window"


def test_no_spoken_segments_requires_a_script_revision():
    verdict = narration.narration_coverage([], TIMELINE_MS / 1000)
    assert verdict["status"] == narration.NEEDS_SCRIPT_REVISION
    assert verdict["reason"] == "no_spoken_segments"


def test_declared_silence_is_complete_but_undeclared_silence_is_not():
    """Intentional silence is a decision; accidental silence is a defect."""
    accidental = narration.narration_coverage(
        [measured("manual-1", 35310)], TIMELINE_MS / 1000)
    declared = narration.narration_coverage(
        [measured("manual-1", 35310)], TIMELINE_MS / 1000, intentional_silence=True)
    assert accidental["status"] == narration.COVERAGE_REVISION_REQUIRED
    assert declared["status"] == narration.COVERAGE_COMPLETE
    assert declared["intentional_silence"] is True


def test_declared_silence_does_not_excuse_an_overrun():
    """Intent cannot override a take that does not fit: it still needs a revision."""
    verdict = narration.narration_coverage(
        [measured("manual-1", 95000)], TIMELINE_MS / 1000, intentional_silence=True)
    assert verdict["status"] == narration.COVERAGE_REVISION_REQUIRED


def test_multi_segment_narration_coverage_is_judged_per_segment():
    segments = [
        measured("a", 20000, 0, 21000),          # 95.2%
        measured("b", 4000, 21000, 50000),       # 13.8% - a screen left silent
        measured("c", 40500, 50000, 90124),      # 101% of window (within tolerance)
    ]
    verdict = narration.narration_coverage(segments, TIMELINE_MS / 1000)
    assert verdict["status"] == narration.COVERAGE_REVISION_REQUIRED
    short = [item["segment_id"] for item in verdict["findings"]
             if item["reason"] == "speech_short_of_window"]
    assert short == ["b"]
    assert verdict["spoken_seconds"] == 64.5


def test_multi_segment_narration_all_speaking_is_complete():
    segments = [
        measured("a", 20000, 0, 21000),
        measured("b", 28000, 21000, 50000),
        measured("c", 40000, 50000, 90124),
    ]
    verdict = narration.narration_coverage(segments, TIMELINE_MS / 1000)
    assert verdict["status"] == narration.COVERAGE_COMPLETE
    assert verdict["findings"] == []


def test_unmeasured_segments_are_not_counted_as_spoken():
    """A segment with no audio_ms was never synthesized; it is silence."""
    segments = [{"segment_id": "a", "start_ms": 0, "end_ms": TIMELINE_MS,
                 "text": APPROVED_TEXT}]
    verdict = narration.narration_coverage(segments, TIMELINE_MS / 1000)
    assert verdict["spoken_seconds"] == 0.0
    assert verdict["status"] == narration.NEEDS_SCRIPT_REVISION


# --- subtitles ------------------------------------------------------------


def test_subtitles_end_at_measured_speech_not_the_authored_window():
    cues = narration.subtitles(
        [measured("manual-1", 35310)], "srt").decode()
    assert "00:00:00,000 --> 00:00:35,310" in cues
    assert "00:01:30,124" not in cues


def test_unsynthesized_text_gets_no_subtitle_cue():
    """A caption must never describe speech that was not generated."""
    cue = narration.subtitles([measured("manual-1", 0, text=APPROVED_TEXT)], "srt")
    assert cue == b""
    blank = narration.subtitles(
        [{"id": "s", "start_ms": 0, "end_ms": 5000, "text": "   "}], "vtt")
    assert blank == b"WEBVTT\n\n"


def test_subtitle_without_measurement_keeps_the_authored_window():
    """Pass-through compatibility: no audio_ms means no measured end to apply."""
    cues = narration.subtitles(
        [{"id": "a", "start_ms": 1000, "end_ms": 4000, "text": "Save the configuration."}],
        "vtt").decode()
    assert "00:00:01.000 --> 00:00:04.000" in cues
    assert "Save the configuration." in cues


def test_subtitle_numbering_skips_silent_segments():
    cues = narration.subtitles([
        measured("a", 5000, 0, 6000, "First line."),
        measured("b", 0, 6000, 9000, "Unspoken line."),
        measured("c", 5000, 9000, 15000, "Third line."),
    ], "srt").decode()
    assert "Unspoken line." not in cues
    assert cues.count("-->") == 2
    assert cues.startswith("1\n") and "\n2\n" in cues


def test_written_estimate_is_not_used_to_place_a_cue():
    """estimated_ms is a plan. A cue placed by it is the original defect."""
    script = narration.validate_script(
        [{"id": "m", "start_ms": 0, "end_ms": TIMELINE_MS, "text": APPROVED_TEXT}],
        TIMELINE_MS)
    assert script[0]["estimated_ms"] == math.ceil(len(APPROVED_TEXT.split()) / 160 * 60000)
    assert script[0]["estimated_ms"] < TIMELINE_MS
    cues = narration.subtitles(
        [{**script[0], "audio_ms": 35310}], "srt").decode()
    assert "00:00:35,310" in cues


def test_speech_seconds_is_authoring_advice_only():
    assert narration.speech_seconds(APPROVED_TEXT, 160) == pytest.approx(28.125, abs=0.001)
    assert narration.speech_seconds("", 160) == 0.0


# --- synthesis gate -------------------------------------------------------


@requires_ffmpeg
def test_synthesize_fails_closed_when_speech_is_short(monkeypatch, tmp_path):
    """The gate runs on the real path, not just the coverage helper.

    The script's window ends 10 s into a 90 s video, so 3 s of speech in a 10 s
    window is the incident shape scaled down: short, not overrunning.
    """
    from app import speech_providers

    def short_synthesizer(request, directory, check):
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "speech.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=22050:duration=3",
                        "-ac", "1", "-c:a", "pcm_s16le", "-y", str(target)], check=True)
        provenance = {"provider": "fake", "voice": "fake", "audio_sha256": "0" * 64}
        return speech_providers.SpeechResult(
            path=target, duration_seconds=3.0, sample_rate=22050, provenance=provenance)

    monkeypatch.setattr(narration, "_segment_synthesizer", lambda: short_synthesizer)
    monkeypatch.setattr(narration, "_request_builder", lambda: lambda options, text: None)
    script = narration.validate_script(
        [{"id": "m", "start_ms": 0, "end_ms": 10000, "text": APPROVED_TEXT}],
        TIMELINE_MS)
    with pytest.raises(narration.NarrationError) as caught:
        narration.synthesize(script, tmp_path, narration.NarrationOptions(), 90.124,
                             lambda: None)
    assert "timing_revision_required" in str(caught.value)
    assert "unintended_silence" in str(caught.value)


@requires_ffmpeg
def test_voice_preview_is_not_gated_by_full_video_coverage(monkeypatch, tmp_path):
    """A short audition sample must still be producible."""
    from app import speech_providers

    def sample_synthesizer(request, directory, check):
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "speech.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=22050:duration=3",
                        "-ac", "1", "-c:a", "pcm_s16le", "-y", str(target)], check=True)
        return speech_providers.SpeechResult(
            path=target, duration_seconds=3.0, sample_rate=22050,
            provenance={"provider": "fake", "voice": "fake", "audio_sha256": "0" * 64})

    monkeypatch.setattr(narration, "_segment_synthesizer", lambda: sample_synthesizer)
    monkeypatch.setattr(narration, "_request_builder", lambda: lambda options, text: None)
    sample = [{"id": "sample", "start_ms": 0, "end_ms": 30000, "text": "Short preview."}]
    output = narration.synthesize(sample, tmp_path, narration.NarrationOptions(), 30,
                                  lambda: None, require_coverage=False)
    assert output.is_file()
    assert narration.synthesis_measurements()["coverage"]["status"] != "complete"

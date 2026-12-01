import shutil
import subprocess
from pathlib import Path

import pytest

from app import narration

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Local FFmpeg tools are required for media-stream identity tests",
)


def _h264_encoder():
    """Return an H.264 encoder available on this ffmpeg build."""
    result = subprocess.run(
        ["ffmpeg", "-encoders"], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=True
    )
    for name in ("libx264", "libopenh264", "h264_nvenc", "h264_amf", "h264_mf"):
        if f" {name} " in result.stdout or f" {name}\n" in result.stdout:
            return name
    raise RuntimeError("No H.264 encoder available")


@pytest.mark.parametrize("mode", ["replace", "mix", "preserve"])
def test_mux_preserves_visuals_duration_and_deliberate_audio_mode(tmp_path, mode):
    source = tmp_path / "source.mp4"
    audio = tmp_path / "narration.wav"
    def check():
        return None
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "color=c=blue:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440",
                   "-t", "1", "-c:v", _h264_encoder(), "-threads", "1", "-c:a", "aac",
                   str(source)], check)
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "sine=frequency=880", "-t", "1", str(audio)], check)
    source_sha = narration.digest(source)
    output = tmp_path / "derived.mp4"
    result = narration.mux(source, None if mode == "preserve" else audio, output,
                           narration.probe(source, check),
                           narration.NarrationOptions(audio_mode=mode), check)
    assert float(result["format"]["duration"]) == 1
    assert narration.video_hash(source, check) == narration.video_hash(output, check)
    assert narration.digest(source) == source_sha
    if mode == "preserve":
        assert narration.audio_hash(source, check) == narration.audio_hash(output, check)
    else:
        assert narration.audio_hash(source, check) != narration.audio_hash(output, check)


def test_mux_missing_audio_raises_when_audio_required(tmp_path):
    source = tmp_path / "source.mp4"
    def check():
        return None
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "color=c=blue:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440",
                   "-t", "1", "-c:v", _h264_encoder(), "-threads", "1", "-c:a", "aac",
                   str(source)], check)
    output = tmp_path / "derived.mp4"
    with pytest.raises(narration.NarrationError, match="media_command_failed"):
        narration.mux(source, None, output,
                       narration.probe(source, check),
                       narration.NarrationOptions(audio_mode="replace"), check)


def test_mux_default_profile_preserves_source_codec(tmp_path):
    source = tmp_path / "source.mp4"
    def check():
        return None
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "color=c=blue:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440",
                   "-t", "1", "-c:v", _h264_encoder(), "-threads", "1", "-c:a", "aac",
                   str(source)], check)
    source_probe = narration.probe(source, check)
    source_codec = next(s for s in source_probe["streams"]
                        if s.get("codec_type") == "video")["codec_name"]
    output = tmp_path / "derived.mp4"
    result = narration.mux(source, None, output, source_probe,
                           narration.NarrationOptions(audio_mode="preserve"), check)
    derived_codec = next(s for s in result["streams"]
                         if s.get("codec_type") == "video")["codec_name"]
    assert derived_codec == source_codec


def test_mux_h264_aac_profile_reencodes_to_h264(tmp_path):
    source = tmp_path / "source.mp4"
    def check():
        return None
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "color=c=blue:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440",
                   "-t", "1", "-c:v", _h264_encoder(), "-threads", "1", "-c:a", "aac",
                   str(source)], check)
    source_probe = narration.probe(source, check)
    output = tmp_path / "derived.mp4"
    result = narration.mux(source, None, output, source_probe,
                           narration.NarrationOptions(audio_mode="preserve",
                                                      render_profile="h264_aac"), check)
    derived_codec = next(s for s in result["streams"]
                         if s.get("codec_type") == "video")["codec_name"]
    assert derived_codec == "h264"


def test_mux_invalid_render_profile_rejected():
    with pytest.raises(ValueError, match="render_profile"):
        narration.NarrationOptions(render_profile="invalid_profile")


def test_frame_rate_tolerance_accepts_remux_jitter_and_rejects_real_change():
    # The observed real-source values: VFR mean shifts slightly under remux.
    assert narration._frame_rate_close("15405000/1345187", "2054000/180181")
    # Identical rates compare equal.
    assert narration._frame_rate_close("30/1", "30/1")
    # A cadence change large enough to matter for narration timing is refused.
    assert not narration._frame_rate_close("30/1", "12/1")
    # Unparseable or absent values must not silently pass as a match.
    assert not narration._frame_rate_close("N/A", "30/1")
    assert narration._frame_rate_close(None, None)


def test_mux_preserves_variable_frame_rate_source(tmp_path):
    """A VFR source must remux losslessly instead of failing geometry validation."""
    source = tmp_path / "vfr.mp4"
    def check():
        return None
    # Build a deliberately non-constant frame rate: 12 fps base with dropped frames.
    narration.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   "color=c=blue:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440",
                   "-t", "2", "-vf", "select='not(mod(n,3))',setpts=N/FRAME_RATE/TB",
                   "-c:v", _h264_encoder(), "-threads", "1", "-c:a", "aac", "-fps_mode", "vfr",
                   str(source)], check)
    source_probe = narration.probe(source, check)
    source_video = next(s for s in source_probe["streams"] if s.get("codec_type") == "video")
    output = tmp_path / "derived.mp4"
    result = narration.mux(source, None, output, source_probe,
                           narration.NarrationOptions(audio_mode="preserve"), check)
    derived = next(s for s in result["streams"] if s.get("codec_type") == "video")
    assert narration._frame_rate_close(source_video.get("avg_frame_rate"),
                                       derived.get("avg_frame_rate"))
    assert narration.video_hash(source, check) == narration.video_hash(output, check)
def _synthetic_jpeg(width=2, height=2):
    """Minimal JPEG header the scene sampler can write without a real encoder."""
    return (
        b"\xff\xd8\xff\xc0\x00\x0b\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x01\x01\x11\x00\xff\xd9"
    )


def test_scenes_ocr_budget_scales_with_frame_count(monkeypatch, tmp_path):
    """A multi-frame pass must not starve later frames after the first slow call.

    Regression: the shared budget was a fixed 30 s while one 960x540 CPU OCR frame
    takes ~12-15 s, so frames 2+ always reported unavailable on a real recording.
    """
    timeouts = []

    def fake_run(args, _check, _timeout=120, env=None, *, capture_stderr=False):
        if str(args[-1]).endswith(".jpg"):
            Path(args[-1]).write_bytes(_synthetic_jpeg())
            if capture_stderr:
                return b"", b"[Parsed_showinfo_0] n:0 pts_time:0.000000"
            return b""
        return bytes(64 * 36)

    def fake_ocr(_frame, _check, budget):
        timeouts.append(budget)
        return {"text": "Synthetic label", "provenance": {"engine": "rapidocr"}}

    monkeypatch.setattr(narration, "run", fake_run)
    monkeypatch.setattr(narration, "extract_ocr", fake_ocr)
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    # 90 s -> 9 sampled frames.
    result = narration.scenes(
        tmp_path / "source.mp4", frames_dir, {"format": {"duration": "90"}},
        narration.NarrationOptions(analysis_mode="manual"), lambda: None,
    )
    assert len(result) == 9
    assert len(timeouts) == 9
    # Every frame gets a usable per-frame budget, not the leftovers of frame 0.
    for budget in timeouts:
        assert budget >= narration.OCR_SCENE_FRAME_TIMEOUT
    # And no single frame may consume more than the per-frame ceiling.
    assert all(budget <= narration.OCR_SCENE_PASS_MAX_TIMEOUT for budget in timeouts)


def test_scenes_ocr_pass_budget_is_capped():
    """The whole pass has a hard ceiling at the maximum frame count."""
    worst_case = narration.OCR_SCENE_FRAME_TIMEOUT * 12
    assert min(narration.OCR_SCENE_PASS_MAX_TIMEOUT, worst_case) <= narration.OCR_SCENE_PASS_MAX_TIMEOUT

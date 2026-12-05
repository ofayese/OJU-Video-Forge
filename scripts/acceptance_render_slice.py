"""Produce one real rendered artifact through the worker and FFprobe it.

This is a standalone evidence generator (not a test): it drives the real render
worker with real FFmpeg over synthetic media and writes the FFprobe report plus
hashes to the evidence directory, so the acceptance claim is backed by an
inspectable file rather than only a passing assertion.
"""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

# Allow running as `python scripts/acceptance_render_slice.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import worker  # noqa: E402
from app.core import Base, Job, Project, ProjectMembership, User  # noqa: E402


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    encoder = next(
        n for n in ("libx264", "libopenh264", "h264_nvenc")
        if f" {n} " in subprocess.run(
            [shutil.which("ffmpeg"), "-hide_banner", "-encoders"],
            capture_output=True, text=True).stdout
    )

    root = Path(tempfile.mkdtemp(prefix="ovf-slice-")).resolve()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(engine, expire_on_commit=False)

    # Patch worker globals to this throwaway environment.
    rendering_root = root / "artifacts"
    rendering_root.mkdir()
    worker.ARTIFACT_ROOT = rendering_root
    worker.SessionLocal = session_factory

    # Synthetic media: a 1s clip WITH an audio stream.
    inputs = rendering_root / "fixture"
    inputs.mkdir()
    clip = inputs / "clip.mp4"
    subprocess.run([
        shutil.which("ffmpeg"), "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=24:duration=1",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:v", encoder, "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip),
    ], check=True)

    job_id = str(uuid.uuid4())
    project_id = str(uuid.uuid4())
    username = "evidence-owner"
    user_id = str(uuid.uuid4())

    # Stage the clip where the worker's input stager expects MediaAsset storage.
    storage_key = f"projects/{project_id}/media/{uuid.uuid4()}.mp4"
    dest = rendering_root / storage_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(clip, dest)
    digest = sha256(dest)
    size = dest.stat().st_size
    path_name = Path(storage_key).name

    with session_factory() as db:
        db.add(User(id=user_id, username=username, password_hash="x"))
        db.add(Project(id=project_id, owner=username, name="Evidence project"))
        db.add(ProjectMembership(project_id=project_id, user_id=user_id, role="owner"))
        from app.core import MediaAsset
        media_id = dest.stem
        db.add(MediaAsset(id=media_id, project_id=project_id, filename="clip.mp4",
                          media_type="video/mp4", size_bytes=size, sha256=digest,
                          storage_key=storage_key))
        spec = {
            "timeline": {
                "version": 1,
                "clips": [{"path": path_name, "in_ms": 0, "out_ms": 1000}],
                "output": {"profile": "hd", "format": "mp4"},
            },
            "input_manifest": [{
                "id": media_id, "path": path_name, "storage_key": storage_key,
                "sha256": digest, "size_bytes": size,
            }],
        }
        db.add(Job(id=job_id, owner=username, project_id=project_id,
                   operation="render_timeline_v1", status="queued", spec=spec))
        db.commit()

    worker.execute(job_id)

    with session_factory() as db:
        job = db.scalar(select(Job).where(Job.id == job_id))
        status = job.status
        artifact_rel = job.artifact

    artifact = rendering_root / (artifact_rel or "")
    probe = json.loads(subprocess.run(
        [shutil.which("ffprobe"), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(artifact)],
        capture_output=True, text=True, check=True).stdout)
    provenance = json.loads((rendering_root / job_id / "provenance.json").read_text())

    report = {
        "job_id": job_id,
        "project_id": project_id,
        "job_status": status,
        "artifact_path": str(artifact),
        "artifact_size_bytes": artifact.stat().st_size,
        "artifact_sha256": sha256(artifact),
        "ffprobe": probe,
        "provenance_output_sha256": provenance.get("output_sha256"),
        "shot_sequence": [s.get("codec_type") for s in probe["streams"]],
    }
    (out_dir / "render-evidence.json").write_text(json.dumps(report, indent=2))
    print("job_status:", status)
    print("artifact:", artifact)
    print("sha256:", report["artifact_sha256"])
    print("duration:", probe["format"]["duration"])
    print("streams:", report["shot_sequence"])
    return 0 if status == "awaiting_review" and "video" in report["shot_sequence"] else 1


if __name__ == "__main__":
    import sys
    raise SystemExit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")))

from __future__ import annotations

import subprocess
import sys
import tempfile
from difflib import unified_diff
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# pip, setuptools, wheel and related packaging tools are excluded from pip-compile
# output by default (pip-compile treats them as "unsafe" to pin), so --allow-unsafe
# is not passed (it would force their inclusion). Some of them are still required at
# install time and must be pinned and hashed manually in the lock file for
# `pip install --require-hashes` to succeed:
#   - pip is required by pip-api (transitive dep of pip-audit).
#   - setuptools is required at runtime by pip-tools==7.7.0.
# Both are pinned to current, non-vulnerable versions (CVE-2025-47273 was fixed in
# setuptools 78.1.1; the pin here is 84.2.1). Manually pinned packages are excluded
# from the lock comparison below, because pip-compile never emits them.
COMPARISON_EXCLUSIONS = {
    "requirements-dev.lock.txt": ("pip", "setuptools"),
    # Host-specific markers that pip-compile injects for whichever platform it
    # runs on. The TTS lock is generated for linux/x86_64 (its only target); on a
    # Windows host the checker would otherwise report colourama/win32-setctime as
    # missing from a lock that is never installed on Windows.
    "requirements-narration-tts.lock.txt": ("colorama", "win32-setctime"),
    # requirements-narration.lock.txt targets the Linux narration container but was
    # generated on a Windows host, so it carries a `colorama ; sys_platform ==
    # "win32"` marker that Linux pip-compile never emits. Ignore it in the
    # comparison (pip skips the marker when installing on Linux).
    "requirements-narration.lock.txt": ("colorama",),
}
# Locks whose generator must pass --allow-unsafe. The neural TTS lock needs it:
# spacy/thinc require setuptools at runtime, and a --require-hashes install
# cannot satisfy that requirement without setuptools being pinned and hashed.
ALLOW_UNSAFE_LOCKS = frozenset({"requirements-narration-tts.lock.txt"})
# Extra index used to resolve a lock whose CPU-only wheels live on the PyTorch
# index (torch==…+cpu has no PyPI wheel for linux/x86_64).
EXTRA_INDEX_LOCKS = {
    "requirements-narration-tts.lock.txt": "https://download.pytorch.org/whl/cpu",
}
# Locks resolved for a fixed platform because that is the only platform they are
# installed on. pip-tools exposes no --platform/--python-version, so the lock is
# simply generated on the host and the host-only markers are excluded above.
PLATFORM_LOCKS: dict[str, tuple[str, str, str]] = {}
LOCKS = (
    (ROOT / "requirements.txt", ROOT / "requirements.lock.txt"),
    (ROOT / "requirements-dev.txt", ROOT / "requirements-dev.lock.txt"),
    (ROOT / "requirements-narration.txt", ROOT / "requirements-narration.lock.txt"),
    # Local neural TTS (Kokoro). Compiled on linux/x86_64 against the PyTorch CPU
    # index, because that is the only place torch ships a CPU-only wheel with an
    # x86-64 manylinux build the worker image can install with --require-hashes.
    (ROOT / "requirements-narration-tts.txt", ROOT / "requirements-narration-tts.lock.txt"),
)


def _lock_content(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ovf-lock-check-") as temp_dir:
        for source, committed in LOCKS:
            # A lock pair whose source manifest is absent from this branch (e.g.
            # the neural-TTS manifest, which is not yet on main) is not checked;
            # it is picked up automatically once the manifest lands.
            if not source.is_file():
                continue
            generated = Path(temp_dir) / committed.name
            command = [
                sys.executable,
                "-m",
                "piptools",
                "compile",
                "--quiet",
                "--generate-hashes",
                "--constraint",
                str(committed),
            ]
            if committed.name in ALLOW_UNSAFE_LOCKS:
                command.append("--allow-unsafe")
            if committed.name in EXTRA_INDEX_LOCKS:
                command += ["--extra-index-url", EXTRA_INDEX_LOCKS[committed.name]]
            result = subprocess.run(
                command + ["--output-file", str(generated), str(source)],
                cwd=ROOT,
                check=False,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
            )
            if result.returncode:
                print(
                    f"ERROR: pip-compile failed for {source.name} "
                    f"(exit {result.returncode})",
                    file=sys.stderr,
                )
                if result.stderr:
                    print(result.stderr, file=sys.stderr)
                return result.returncode
            if _lock_content(generated) != _lock_content(committed):
                # Filter out packages that pip-compile excludes from output but
                # are manually present in the committed lock file (e.g. pip for
                # --require-hashes compatibility). Removes the package line plus
                # all its hash/via lines.
                exclusions = COMPARISON_EXCLUSIONS.get(committed.name, ())

                def _filter(lines: list[str]) -> list[str]:
                    result = []
                    skipping = False
                    for line in lines:
                        if skipping:
                            # Still inside excluded package block: skip hash/via lines
                            if line and not line.startswith("--hash=") and not line.lstrip().startswith("#"):
                                skipping = False
                            else:
                                continue
                        if any(line.startswith(pkg + "==") for pkg in exclusions):
                            skipping = True
                            continue
                        result.append(line)
                    return result

                committed_filtered = _filter(_lock_content(committed))
                generated_filtered = _filter(_lock_content(generated))
                if committed_filtered != generated_filtered:
                    print(
                        f"ERROR: {committed.name} is stale; regenerate it with pip-compile",
                        file=sys.stderr,
                    )
                    diff = unified_diff(
                        committed_filtered,
                        generated_filtered,
                        fromfile=committed.name,
                        tofile="generated",
                        lineterm="",
                    )
                    for index, line in enumerate(diff):
                        if index == 40:
                            print("... diff truncated ...", file=sys.stderr)
                            break
                        print(line, file=sys.stderr)
                    return 1
    print("PASS: committed Python locks match their manifests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

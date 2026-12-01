#!/bin/sh
# Read-only artifact integrity check for the located narrated deliverable.
# Run inside the render-worker container (it owns the artifact volume read-write):
#   docker exec oju-video-forge-render-worker-1 sh /dev/stdin < verify-artifacts.sh
set -u
cd "${ARTIFACT_ROOT:-/artifacts}" || exit 1
for f in \
  d61b1186-ce12-4d93-8bd2-39056f021705/cf8dcd4d-1d74-418f-a9f9-18a227dc8f9f/video.mp4 \
  d61b1186-ce12-4d93-8bd2-39056f021705/223fb130-5f38-45b7-a386-ed4015fbf5a8/narration.wav \
  d61b1186-ce12-4d93-8bd2-39056f021705/133ec3e3-7836-4648-bce8-a401645086a8/narration.srt \
  d61b1186-ce12-4d93-8bd2-39056f021705/c85e2af8-ad26-4521-91df-f7c7be183f3c/narration.vtt \
  d61b1186-ce12-4d93-8bd2-39056f021705/ce1a374f-cae5-463a-9c5e-db9f1be942b3/provenance.json \
  0a23e9e8-7b51-4099-85a6-cf374d2f478c/inputs/render-5dyox_0u/output.mp4
do
  if [ -f "$f" ]; then
    echo "FOUND $f size=$(stat -c%s "$f") sha256=$(sha256sum "$f" | cut -d' ' -f1)"
  else
    echo "MISSING $f"
  fi
done

#!/bin/sh
set -u
cd "${ARTIFACT_ROOT:-/artifacts}" || exit 1
echo "===== provenance.json ====="
cat d61b1186-ce12-4d93-8bd2-39056f021705/ce1a374f-cae5-463a-9c5e-db9f1be942b3/provenance.json
echo ""
echo "===== narration.srt ====="
cat d61b1186-ce12-4d93-8bd2-39056f021705/133ec3e3-7836-4648-bce8-a401645086a8/narration.srt

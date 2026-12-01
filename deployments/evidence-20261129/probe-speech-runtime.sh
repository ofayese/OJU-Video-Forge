#!/bin/sh
# Read-only: report which speech providers the running worker can actually use.
# Inspects runtime + provisioned models only. Downloads nothing, starts nothing.
set -u
echo "== espeak-ng =="
command -v espeak-ng || echo "espeak-ng: ABSENT"
echo
echo "== kokoro python package =="
python -c "import kokoro, sys; print('kokoro', getattr(kokoro, '__version__', 'unknown'))" 2>&1 | tail -2
echo
echo "== model directories =="
for d in /models /models/tts /models/kokoro /opt/models; do
  if [ -d "$d" ]; then echo "--- $d"; ls -la "$d" 2>/dev/null | head -15; fi
done
echo
echo "== provisioned kokoro weights anywhere (depth 5) =="
find / -maxdepth 5 \( -name 'kokoro-v1_0.pth' -o -name 'provisioning.json' \) 2>/dev/null | head -10
echo
echo "== chatterbox / torch =="
python -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())" 2>&1 | tail -1
python -c "import chatterbox; print('chatterbox present')" 2>&1 | tail -1
echo
echo "== narration-related env (no secrets printed) =="
env | grep -iE '^(NARRATION_(TTS|SPEECH|KOKORO)|KOKORO_|ELEVENLABS_)' | sed -E 's/(KEY|TOKEN|SECRET)=.*/\1=<set>/' || echo "none"

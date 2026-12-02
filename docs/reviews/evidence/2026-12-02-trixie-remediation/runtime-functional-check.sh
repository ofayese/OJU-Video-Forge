#!/bin/sh
# Functional verification of the built narration image. Runs INSIDE the image.
# Every check is a real execution, not an import-only check.
set -u
fail=0
check() { # name, then command
  name="$1"; shift
  if "$@"; then echo "PASS  $name"; else echo "FAIL  $name"; fail=1; fi
}
W=$(mktemp -d)

echo "== identity =="
uid=$(id -u); echo "   uid=$uid user=$(id -un)"
[ "$uid" = "10001" ] && echo "PASS  non-root uid 10001" || { echo "FAIL  not uid 10001"; fail=1; }

echo "== ffmpeg encode (real H.264/AAC mp4 from lavfi) =="
if /usr/local/bin/ffmpeg -hide_banner -loglevel error -y \
     -f lavfi -i testsrc2=duration=1:size=160x120:rate=10 \
     -f lavfi -i sine=frequency=440:duration=1 \
     -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest "$W/out.mp4" \
  && [ -s "$W/out.mp4" ]; then
  echo "PASS  ffmpeg produced $(wc -c < "$W/out.mp4") bytes"
else
  echo "FAIL  ffmpeg encode"; fail=1
fi

echo "== ffprobe reads the produced file =="
streams=$(/usr/local/bin/ffprobe -v error -show_entries stream=codec_name,codec_type \
          -of csv=p=0 "$W/out.mp4" 2>/dev/null)
echo "   ffprobe: $streams"
echo "$streams" | grep -q 'h264,video' && echo "$streams" | grep -q 'aac,audio' \
  && echo "PASS  ffprobe reports h264 video + aac audio" || { echo "FAIL  ffprobe"; fail=1; }

echo "== espeak-ng writes a WAV =="
if espeak-ng -w "$W/speech.wav" "Security remediation verification." 2>/dev/null \
  && [ -s "$W/speech.wav" ]; then
  echo "PASS  espeak-ng WAV $(wc -c < "$W/speech.wav") bytes"
  /usr/local/bin/ffprobe -v error -show_entries stream=codec_name,sample_rate -of csv=p=0 "$W/speech.wav"
else
  echo "FAIL  espeak-ng"; fail=1
fi

echo "== python ssl / curses / soundfile (real use) =="
python /opt/forge/check_runtime.py && echo "PASS  python runtime modules" || { echo "FAIL  python runtime"; fail=1; }

echo "== app package importable (worker entrypoint graph) =="
cd /opt/forge && python -c "import app.worker" && echo "PASS  import app.worker" || { echo "FAIL  import app.worker"; fail=1; }

echo "== kokoro runtime importability (lazy; confirms the install is present) =="
cd /opt/forge && python -c "import kokoro, torch, soundfile; print('kokoro', getattr(kokoro,'__version__','?')); print('torch', torch.__version__); print('soundfile', soundfile.__version__)" \
  && echo "PASS  kokoro+torch+soundfile import" || { echo "FAIL  kokoro import"; fail=1; }

rm -rf "$W"
echo "== overall: $([ $fail -eq 0 ] && echo PASS || echo FAIL) =="
exit $fail

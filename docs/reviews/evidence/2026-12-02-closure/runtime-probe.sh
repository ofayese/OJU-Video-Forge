echo "uid=$(id -u)"
grep -E '^(CapEff|CapBnd):' /proc/self/status
echo "ffmpeg: $(ffmpeg -version | head -1)"
echo "ffprobe: $(ffprobe -version | head -1)"
python - <<'PY'
import ssl, curses, soundfile, kokoro, torch
print("openssl:", ssl.OPENSSL_VERSION)
print("curses: OK")
print("soundfile:", soundfile.__version__)
print("kokoro: OK")
print("torch:", torch.__version__)
PY
# FFmpeg encode + probe round trip
ffmpeg -loglevel error -f lavfi -i testsrc2=size=160x120:rate=10 -t 1 -c:v libx264 -pix_fmt yuv420p -y /tmp/v.mp4
echo "encoded: $(ffprobe -v error -show_entries stream=codec_name,width,height -of csv=p=0 /tmp/v.mp4)"
# espeak-ng WAV synthesis, then soundfile read
espeak-ng -w /tmp/e.wav "narration closure probe"
echo "espeak bytes: $(stat -c%s /tmp/e.wav)"
python - <<'PY'
import soundfile
data, rate = soundfile.read("/tmp/e.wav")
print(f"soundfile read: frames={len(data)} rate={rate}")
PY

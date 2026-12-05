export DEBIAN_FRONTEND=noninteractive
apt-get -y remove --purge perl-base || dpkg --remove --force-depends --force-remove-protected --force-remove-essential perl-base
echo "removal done"
dpkg -l 2>/dev/null | awk '/^ii|^hi|^rc/ {print $1, $2}' | grep perl || echo "no perl rows"
echo "=== functional ==="
ffmpeg -version | head -1
espeak-ng -w /tmp/t.wav "probe after perl removal" && echo "espeak_ok $(stat -c%s /tmp/t.wav)"
python -c "import ssl,curses,soundfile;print('imports ok',ssl.OPENSSL_VERSION)"
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=size=64x64:rate=5 -t 1 -c:v libx264 -pix_fmt yuv420p -y /tmp/v.mp4 && echo x264_ok
echo "=== kokoro as uid 10001 ==="
setpriv --reuid=10001 --regid=10001 --clear-groups python /probe.py 2>&1 | grep -E "provider status|SYNTHESIS|initializ|CACHE" || true

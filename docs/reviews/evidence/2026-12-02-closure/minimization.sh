echo "=== dependent reverse tree (what requires the vulnerable packages) ==="
for p in libncursesw6 libtinfo6 libexpat1 libsqlite3-0 libsystemd0 libudev1 libx11-6 perl-base util-linux libacl1; do
  echo "--- $p ---"
  apt-cache rdepends --installed --no-recommends --no-suggests --no-enhances "$p" 2>/dev/null | tail -n +3 | head -8
done
echo "=== essential / priority ==="
dpkg-query -W -f='${Package} ${Priority} ${Essential}\n' | grep -E '^(util-linux|libacl1|perl-base|libx11-6|libsystemd0|libexpat1|libsqlite3-0|libncursesw6|libtinfo6|openssl|libsndfile1) '
echo "=== simulation: purge the trivially-optional ones (no change) ==="
apt-get -s remove --purge libx11-6 libx11-data libx11-xcb1 2>&1 | tail -4
echo "=== simulation: remove perl-base ==="
apt-get -s remove perl-base 2>&1 | tail -4
echo "=== simulation: remove libexpat1 ==="
apt-get -s remove libexpat1 2>&1 | tail -4

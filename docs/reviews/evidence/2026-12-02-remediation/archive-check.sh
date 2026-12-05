export DEBIAN_FRONTEND=noninteractive
apt-get update >/dev/null 2>&1
echo "=== trixie sources ==="
grep -hE '^(deb|URIs|Suites|Components)' /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null | head -12
echo "=== installed vs archive candidate for the flagged packages ==="
for p in libssl3t64 openssl openssl-provider-legacy libexpat1 libsqlite3-0 libsystemd0 libudev1 \
         libsndfile1 libacl1 util-linux libmount1 libblkid1 libuuid1 libsmartcols1 liblastlog2-2 \
         bsdutils mount libx11-6 libx11-data libx11-xcb1 libncursesw6 libtinfo6 ncurses-base; do
  inst=$(dpkg-query -W -f='${Version}' "$p" 2>/dev/null)
  cand=$(apt-cache policy "$p" 2>/dev/null | awk '/Candidate:/{print $2}')
  if [ "$inst" = "$cand" ]; then flag=same; else flag="DIFFERS"; fi
  printf '%-24s installed=%-28s candidate=%-28s %s\n' "$p" "$inst" "$cand" "$flag"
done
echo "=== package versions of the same name currently in archive ==="
apt-cache madison libssl3t64 libexpat1 libsqlite3-0 util-linux 2>/dev/null
echo "=== simulated upgrade ==="
apt-get -s upgrade 2>/dev/null | grep -E '^Inst ' | head -20

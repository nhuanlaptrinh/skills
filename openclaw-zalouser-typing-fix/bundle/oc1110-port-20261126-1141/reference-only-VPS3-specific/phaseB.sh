#!/usr/bin/env bash
# Apply ported patches + text-delivery-guard payload to the new zalouser generation, run offline tests.
set -Eeuo pipefail
C=user-anhlaptrinhthu; H=/root/docker-users/data/anhlaptrinhthu/root; PREP=/root/oc1110-prep; S=$(cat $PREP/STAMP2)
GEN=$(dirname $(dirname $(dirname $(dirname $(grep -l '"version": "2026.11.10"' $H/.openclaw/npm/projects/openclaw-zalouser-*/node_modules/@openclaw/zalouser/package.json)))))
PKG=$GEN/node_modules/@openclaw/zalouser
echo "GEN=$GEN"; grep '"version"' $PKG/package.json
(cd $PKG && sha256sum -c --quiet $PREP/pristine.sha) && echo "pristine match"
FILES="dist/.setup/send-pZM09l4B.mjs dist/.setup/monitor-CgiEZlTh.mjs dist/.setup/zalo-js-CarmVXWA.mjs dist/.setup/channel-B4uMhrLj.mjs dist/index.js dist/api.js openclaw.plugin.json"
for f in $FILES; do cp -a $PKG/$f $PKG/$f.bak-$S; cp $PREP/work/$f $PKG/$f; done
for f in $FILES; do case $f in *.json) python3 -m json.tool $PKG/$f >/dev/null;; *) node --check $PKG/$f;; esac; done
G=$H/.openclaw/tools/zalo-text-delivery-guard
cp -a $G/test_guard.mjs $G/test_guard.mjs.bak-$S
cmp $G/guard.mjs $PREP/guard-skill.mjs
cp $PREP/test_guard.mjs $G/test_guard.mjs
CG=/root/.openclaw/npm/projects/$(basename $GEN)/node_modules/@openclaw/zalouser/dist/.setup
cat > $G/deployment.json <<J
{"schema":1,"version":"2026.11.10","note":"anhlaptrinhthu port of openclaw-zalo-text-delivery-guard (installer supports only 2026.9.9); applied by hand $S","pluginSetup":"$CG","coreDist":"/usr/lib/node_modules/openclaw/dist","files":{"send":"send-pZM09l4B.mjs","monitor":"monitor-CgiEZlTh.mjs","low":"zalo-js-CarmVXWA.mjs"},"sources":{"send":"$CG/send-pZM09l4B.mjs","monitor":"$CG/monitor-CgiEZlTh.mjs","low":"$CG/zalo-js-CarmVXWA.mjs"},"guardHash":"$(sha256sum $G/guard.mjs | cut -d' ' -f1)"}
J
docker exec $C node --experimental-vm-modules --test /root/.openclaw/tools/zalo-text-delivery-guard/test_guard.mjs 2>&1 | grep -E "^✖|^not ok|ℹ (pass|fail)"
echo "PATCHED $(TZ=Asia/Ho_Chi_Minh date +%T)"

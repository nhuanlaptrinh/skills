#!/usr/bin/env bash
# Downtime phase: stop, fresh snapshot, swap core to staged 2026.11.10, update zalouser plugin, patch, test.
set -Eeuo pipefail
C=user-anhlaptrinhthu; H=/root/docker-users/data/anhlaptrinhthu/root; B=/root/backups; PREP=/root/oc1110-prep
S=$(TZ=Asia/Ho_Chi_Minh date +%Y%m%d-%H%M); echo $S > $PREP/STAMP2
ENVSRC='set -a; [ -f /root/.openclaw/token-codex.env ] && . /root/.openclaw/token-codex.env; set +a; export NODE_OPTIONS=--max-old-space-size=2048'
SWAPPED=0
fail() {
  echo "!! FAILED at line $1 — restoring 2026.11.3 and starting gateway"
  if [ $SWAPPED = 1 ]; then
    docker exec $C sh -c "mv /usr/lib/node_modules/openclaw /usr/lib/node_modules/openclaw.2026.11.10-failed-$S && mv /usr/lib/node_modules/openclaw.2026.11.3-old /usr/lib/node_modules/openclaw"
    tar xf $B/anhlaptrinhthu-openclaw-stopped-state-agents-$S.tar -C $H
    rm -rf $H/.openclaw/npm.failed-$S; mv $H/.openclaw/npm $H/.openclaw/npm.failed-$S; tar xf $B/anhlaptrinhthu-openclaw-npm-stopped-$S.tar -C $H
  fi
  docker exec $C supervisorctl start openclaw-gateway; echo "restored at $(TZ=Asia/Ho_Chi_Minh date +%T)"
}
trap 'fail $LINENO' ERR
echo "STOP $(TZ=Asia/Ho_Chi_Minh date +%T)"
docker exec $C supervisorctl stop openclaw-gateway
sleep 2
docker exec $C sh -c '! pgrep -f "^openclaw-gateway$"'
tar cf $B/anhlaptrinhthu-openclaw-stopped-state-agents-$S.tar -C $H .openclaw/state .openclaw/agents .openclaw/openclaw.json
tar cf $B/anhlaptrinhthu-openclaw-npm-stopped-$S.tar -C $H .openclaw/npm
chmod 600 $B/*-$S.tar
echo "SNAPSHOT $(TZ=Asia/Ho_Chi_Minh date +%T)"
docker exec $C sh -c "mv /usr/lib/node_modules/openclaw /usr/lib/node_modules/openclaw.2026.11.3-old && mv /usr/lib/oc1110-stage/lib/node_modules/openclaw /usr/lib/node_modules/openclaw"
SWAPPED=1
docker exec $C openclaw --version | grep -q 2026.11.10
echo "CORE SWAPPED $(TZ=Asia/Ho_Chi_Minh date +%T)"
docker exec $C bash -lc "$ENVSRC; cd /root; timeout 300 openclaw plugins update @openclaw/zalouser@2026.11.10 2>&1 | grep -v 'Skipping invalid skill' | tail -15"
echo "PLUGIN UPDATED $(TZ=Asia/Ho_Chi_Minh date +%T)"
trap - ERR

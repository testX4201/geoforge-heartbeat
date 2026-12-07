#!/bin/bash
# One link of the heartbeat chain: tick every 10 minutes for $MINUTES minutes, saving state to the repo after each tick.
set -u
end=$(( $(date +%s) + ${MINUTES:-345}*60 ))
git config user.name "geoforge-heartbeat"
git config user.email "actions@users.noreply.github.com"
while :; do
  start=$(date +%s)
  git pull -q --rebase origin main || true
  if [ -f STOP ]; then echo "STOP file present; not ticking"; exit 0; fi
  echo "tick $(date -u +%Y-%m-%dT%H:%M:%SZ) (console only; state.json/heartbeat.log are committed when they change)"
  timeout 2400 python3 heartbeat.py || echo "tick exited non-zero"
  tail -n 2000 heartbeat.log > heartbeat.log.tmp && mv heartbeat.log.tmp heartbeat.log
  git add state.json heartbeat.log
  if ! git diff --cached --quiet; then
    git commit -qm "heartbeat tick"
    for i in 1 2 3 4 5; do git pull -q --rebase -X theirs origin main && git push -q origin HEAD:main && break; sleep 5; done
  fi
  now=$(date +%s)
  [ $(( now + 600 )) -ge "$end" ] && break
  wait=$(( 600 - (now - start) )); [ "$wait" -gt 0 ] && sleep "$wait"
done

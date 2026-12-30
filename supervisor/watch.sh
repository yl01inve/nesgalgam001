#!/bin/bash
# Watchdog for the cron job (no_agent): prints the final report ONLY when the master has
# reached a terminal state, and only once. Empty stdout => cron sends nothing at all.
D=/root/nesgalgam001
S="$D/supervisor/STATUS.md"
FLAG="$D/supervisor/.reported"
st=$(head -1 "$S" 2>/dev/null | tr -d '\r')
if [ "$st" != "DONE" ] && [ "$st" != "STOPPED" ]; then
  exit 0
fi
if [ -f "$FLAG" ] && [ "$(cat "$FLAG")" = "$st" ]; then
  exit 0
fi
echo "$st" > "$FLAG"
echo "nesgalgam001 主控進入終止狀態:$st"
echo "$(date -Is)"
echo
echo "=== supervisor/STATUS.md ==="
cat "$S" 2>/dev/null
echo
echo "=== supervisor/deliverables.md ==="
cat "$D/supervisor/deliverables.md" 2>/dev/null || echo "(無)"
echo
if [ -f "$D/supervisor/FINAL_REPORT.md" ]; then
  echo "=== supervisor/FINAL_REPORT.md ==="
  cat "$D/supervisor/FINAL_REPORT.md"
fi

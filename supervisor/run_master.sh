#!/bin/bash
# Persistent master loop for nesgalgam001: hands the brief to pi+deepseek (model A) every 10 min,
# continuing the same session so its notes/state survive.
D=/root/nesgalgam001
cd "$D" || exit 1
mkdir -p supervisor verify logs
echo "MASTER_START $(date -Is) pid=$$" >> supervisor/master.log
FIRST=1
for i in $(seq 1 600); do
  echo "===== MASTER ROUND $i $(date -Is) =====" >> supervisor/master.log
  if [ "$FIRST" = "1" ]; then
    pi --provider llama21000 --model deepseek --thinking max -p "$(cat supervisor/SUPERVISOR.md)" >> supervisor/master.log 2>&1
    FIRST=0
  else
    pi --provider llama21000 --model deepseek --thinking max --continue -p "$(cat supervisor/TICK.md)" >> supervisor/master.log 2>&1
  fi
  echo "-- MASTER round $i done $(date -Is) status=$(head -1 supervisor/STATUS.md 2>/dev/null | cut -c1-40)" >> supervisor/master.log
  st=$(head -1 supervisor/STATUS.md 2>/dev/null | tr -d '\r')
  if [ "$st" = "DONE" ] || [ "$st" = "STOPPED" ]; then
    echo "MASTER_TERMINAL $st $(date -Is)" >> supervisor/master.log
    break
  fi
  sleep 600
done
echo "MASTER_EXIT $(date -Is)" >> supervisor/master.log

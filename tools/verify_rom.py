#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_rom.py -- compare a tools/verify_rom.mjs dump with screens.json.

usage: /usr/bin/python3 tools/verify_rom.py <dump.bin> [screens.json]

The ROM index order is the JSON insertion order of screens.json (grouped by
window), NOT sorted order, so this script uses list(screens.keys()).
"""
import json
import os
import sys
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
dump = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "build/rom_dump.bin")
spath = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "art/nes/screens.json")

screens = json.load(open(spath))
keys = list(screens.keys())
data = np.fromfile(dump, dtype=np.uint8).reshape(-1, 1920).astype(int)
fails = 0
worst = 0
for k, sid in enumerate(keys):
    exp = np.array(screens[sid]["nt"] + screens[sid]["exram"], dtype=int)
    diff = int(np.abs(data[k] - exp).max())
    worst = max(worst, diff)
    if diff:
        fails += 1
        if fails <= 5:
            print("MISMATCH", k, sid, "maxdiff", diff)
print("screens=%d exact=%d fails=%d worst_diff=%d"
      % (len(keys), len(keys) - fails, fails, worst))
print("RESULT:", "PASS" if fails == 0 else "FAIL")

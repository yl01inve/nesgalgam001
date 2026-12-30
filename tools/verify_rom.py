#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_rom.py -- compare a tools/verify_rom.mjs gallery dump with screens.json.

usage: /usr/bin/python3 tools/verify_rom.py <dump.bin> [screens.json]

The ROM index order is the JSON insertion order of screens.json (grouped by
window), NOT sorted order, so this script uses list(screens.keys()).

The gallery screen draws a text HUD on the top 8px (tile row 0), which
overwrites the first 32 nametable slots with glyph tiles; that row is excluded
from the comparison (the underlying artwork is checked by verify_pack.py and
verify_img.py which compare the full frame).
"""
import json
import os
import sys
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
dump = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "build/rom_dump.bin")
spath = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "art/nes/screens.json")

SKIP = 64  # gallery HUD overlays tile rows 0-1 (title text + NNN/296 counter)

screens = json.load(open(spath))
keys = list(screens.keys())
data = np.fromfile(dump, dtype=np.uint8).reshape(-1, 1920).astype(int)
fails = 0
worst = 0
for k, sid in enumerate(keys):
    nt = screens[sid]["nt"]
    ex = screens[sid]["exram"]
    exp = np.array(nt + ex, dtype=int)
    got = data[k]
    # compare nt[SKIP:] and exram[SKIP:]
    a = np.concatenate([got[SKIP:960], got[960 + SKIP:1920]])
    b = np.concatenate([exp[SKIP:960], exp[960 + SKIP:1920]])
    diff = int(np.abs(a - b).max()) if a.size else 0
    worst = max(worst, diff)
    if diff:
        fails += 1
        if fails <= 5:
            print("MISMATCH", k, sid, "maxdiff", diff)
print("screens=%d exact=%d fails=%d worst_diff=%d (excl. top HUD row)"
      % (len(keys), len(keys) - fails, fails, worst))
print("RESULT:", "PASS" if fails == 0 else "FAIL")

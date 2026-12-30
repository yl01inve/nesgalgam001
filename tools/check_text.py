#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_text.py -- verify a dumped nametable+ExRAM contains exactly the
expected screen PLUS the expected Chinese dialogue glyphs.

usage: /usr/bin/python3 tools/check_text.py <dump.bin> <screen_idx|screen_id> <text_id|none>

Method: start from screens.json[screen]'s nt/exram, overlay the resolved glyphs
of the text record (glyph_map.json / build/story_map.json) at the dialogue-box
positions (line0 ty=25, line1 ty=27, tx=1+2i), then compare the full 960-tile
nametable and ExRAM byte-for-byte with the emulator dump.
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")


def overlay_glyph(nt, ex, glyph, win, ch, row, col):
    bank, tile = glyph[str(win)][ch]
    for (r, c, k) in [(row, col, 0), (row, col + 1, 1),
                      (row + 1, col, 2), (row + 1, col + 1, 3)]:
        idx = r * 32 + c
        nt[idx] = int(tile) + k
        ex[idx] = (3 << 6) | int(bank)


def main():
    dump, sid_arg, tid_arg = sys.argv[1], sys.argv[2], sys.argv[3]
    aff_arg = sys.argv[4] if len(sys.argv) > 4 else "none"
    screens = json.load(open(os.path.join(NESDIR, "screens.json")))
    glyph = json.load(open(os.path.join(NESDIR, "glyph_map.json")))
    story = json.load(open(os.path.join(ROOT, "build/story_map.json")))
    names = story["screens"]

    if sid_arg in screens:
        screen_id = sid_arg
    else:
        screen_id = names[int(sid_arg)]

    nt = [int(v) for v in screens[screen_id]["nt"]]
    ex = [int(v) for v in screens[screen_id]["exram"]]
    win = int(screens[screen_id]["win"])

    drawn = []
    if tid_arg != "none":
        tid = int(tid_arg)
        text = story["texts"][tid]
        assert int(text["win"]) == win, "text window != screen window"
        for li, line in enumerate(text["lines"]):
            row = 25 if li == 0 else 27
            drawn.append(line)
            for i, ch in enumerate(line):
                overlay_glyph(nt, ex, glyph, win, ch, row, 1 + 2 * i)

    aff_drawn = ""
    if aff_arg != "none":
        v = min(int(aff_arg), 99)
        aff_drawn = "好感度 %d" % v
        for i, ch in enumerate("好感度"):
            overlay_glyph(nt, ex, glyph, win, ch, 22, 1 + 2 * i)
        if v >= 10:
            overlay_glyph(nt, ex, glyph, win, str(v // 10), 22, 8)
        overlay_glyph(nt, ex, glyph, win, str(v % 10), 22, 10)

    data = np.fromfile(dump, dtype=np.uint8)
    if data.size != 1920:
        raise SystemExit("dump must be 1920 bytes, got %d" % data.size)
    dnt = data[:960].astype(int)
    dex = data[960:].astype(int)
    ent = np.array(nt, int)
    eex = np.array(ex, int)
    dnt_diff = int(np.abs(dnt - ent).max())
    dex_diff = int(np.abs(dex - eex).max())
    nt_bad = int((dnt != ent).sum())
    ex_bad = int((dex != eex).sum())

    print("check_text: screen=%s (win %d) text=%s aff=%s"
          % (screen_id, win, tid_arg, aff_arg))
    for i, line in enumerate(drawn):
        print("  line%d: %s" % (i, line))
    if aff_drawn:
        print("  affection: %s" % aff_drawn)
    print("  nametable mismatches : %d/960 (maxdiff %d)" % (nt_bad, dnt_diff))
    print("  ExRAM mismatches     : %d/960 (maxdiff %d)" % (ex_bad, dex_diff))
    ok = (nt_bad == 0 and ex_bad == 0)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

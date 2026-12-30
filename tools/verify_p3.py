#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_p3.py -- end-to-end acceptance for the P3 dialogue layer.

Runs tools/build.py, then:
  A. screen-load sweep: for ~24 screens spread over all 4 windows (plus title
     and every CG), boot a one-screen ROM and compare the emulator's PPU
     nametable + MMC5 ExRAM against screens.json byte-for-byte.
  B. text sweep: for one dialogue beat inside each of the 4 windows, boot the
     screen+text, dump the same memory and compare against screens.json PLUS
     the resolved dialogue glyphs + affection read-out (tools/check_text.py).

Everything runs the real build_blob/gen_blob.bin and the real chr.bin, so a
PASS transfers to build/nesgalgam001.nes.

usage: /usr/bin/python3 tools/verify_p3.py
"""
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
BUILD = os.path.join(ROOT, "build")


def run(cmd):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(" ".join(cmd) + "\n" + r.stdout + r.stderr)
        raise SystemExit("command failed")


def load_dump(path):
    d = np.fromfile(path, dtype=np.uint8)
    return d[:960].astype(int), d[960:].astype(int)


def main():
    run(["/usr/bin/python3", "tools/build.py"])
    screens = json.load(open(os.path.join(NESDIR, "screens.json")))
    story = json.load(open(os.path.join(BUILD, "story_map.json")))
    names = list(screens.keys())

    # ---------------- A. screen-load sweep ----------------
    bywin = {0: [], 1: [], 2: [], 3: []}
    for i, s in enumerate(names):
        bywin[int(screens[s]["win"])].append(i)
    sample = set()
    for w in range(4):
        idxs = bywin[w]
        for k in range(6):
            sample.add(idxs[k * len(idxs) // 6])
    for s in ["title"] + [x for x in names if x.startswith("cg__")]:
        sample.add(names.index(s))
    sample = sorted(sample)

    a_fail = 0
    for si in sample:
        sid = names[si]
        run(["/usr/bin/python3", "tools/mk_test_text.py", str(si), "none",
             "/tmp/p3_s.nes"])
        run(["node", "tools/dump_state.mjs", "/tmp/p3_s.nes", "/tmp/p3_s.bin",
             "120"])
        nt, ex = load_dump("/tmp/p3_s.bin")
        ent = np.array(screens[sid]["nt"], int)
        eex = np.array(screens[sid]["exram"], int)
        d = max(int(np.abs(nt - ent).max()), int(np.abs(ex - eex).max()))
        status = "ok" if d == 0 else "FAIL"
        if d:
            a_fail += 1
        print("screen[%3d] %-28s win %d  maxdiff %d  %s"
              % (si, sid, screens[sid]["win"], d, status))
    print("A. screen sweep: %d/%d exact" % (len(sample) - a_fail, len(sample)))

    # ---------------- B. text sweep ----------------
    # first text beat found per window
    want = {}
    for p in story["programs"]:
        for b in p["beats"]:
            if b["op"] == "text" and b["text"] != 0xFFFF:
                w = int(screens[names[b["screen"]]]["win"])
                if w not in want:
                    want[w] = (b["screen"], b["text"])
    b_fail = 0
    for w in sorted(want):
        si, tid = want[w]
        run(["/usr/bin/python3", "tools/mk_test_text.py", str(si), str(tid),
             "/tmp/p3_t.nes"])
        run(["node", "tools/dump_state.mjs", "/tmp/p3_t.nes", "/tmp/p3_t.bin",
             "150"])
        r = subprocess.run(["/usr/bin/python3", "tools/check_text.py",
                            "/tmp/p3_t.bin", str(si), str(tid), "0"],
                           cwd=ROOT, capture_output=True, text=True)
        ok = "PASS" in r.stdout
        if not ok:
            b_fail += 1
        line0 = story["texts"][tid]["lines"][0]
        print("text   win %d  screen %3d  text %3d  %-16s %s"
              % (w, si, tid, line0, "PASS" if ok else "FAIL"))
    print("B. text sweep: %d/%d pass" % (len(want) - b_fail, len(want)))

    total = a_fail + b_fail
    print("SUMMARY: screen_exact=%d/%d text_pass=%d/%d FAILS=%d"
          % (len(sample) - a_fail, len(sample),
             len(want) - b_fail, len(want), total))
    print("STATUS:", "DONE" if total == 0 else "FAIL")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_test_screen.py -- build a one-off ROM that boots directly on screen N.

Used to verify screens that the interactive game would take hundreds of
button presses to reach (e.g. window-3 routes).  Everything except the start
index is identical to tools/build.py, so check_render.py results transfer to
the real build.

Usage:
  /usr/bin/python3 tools/mk_test_screen.py 219 /tmp/w3.nes
"""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
SRC = os.path.join(ROOT, "src")
CFG = os.path.join(ROOT, "cfg")
BUILD = os.path.join(ROOT, "build")
NES_LIB = "/usr/share/cc65/lib/nes.lib"


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit("command failed: " + " ".join(cmd))


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    idx, out = int(sys.argv[1]), sys.argv[2]

    game_c = open(os.path.join(SRC, "game.c")).read()
    if "screen_idx = 0;" not in game_c:
        raise SystemExit("cannot find 'screen_idx = 0;' in src/game.c")
    tmp_c = os.path.join(BUILD, "game_test.c")
    tmp_s = os.path.join(BUILD, "game_test.s")
    tmp_o = os.path.join(BUILD, "game_test.o")
    code_bin = os.path.join(BUILD, "code_test.bin")
    open(tmp_c, "w").write(game_c.replace("screen_idx = 0;",
                                          "screen_idx = %d;" % idx))
    run(["cc65", "-O", "-o", tmp_s, tmp_c])
    run(["ca65", "-o", tmp_o, tmp_s])
    run(["ca65", "-o", os.path.join(BUILD, "engine.o"),
         os.path.join(SRC, "engine.s")])
    run(["ld65", "-C", os.path.join(CFG, "engine.cfg"), "-o", code_bin,
         os.path.join(BUILD, "engine.o"), tmp_o, NES_LIB])
    code = open(code_bin, "rb").read()
    if len(code) != 8192:
        raise SystemExit("code size %d" % len(code))

    blob = open(os.path.join(BUILD, "gen_blob.bin"), "rb").read()
    chr_data = open(os.path.join(NESDIR, "chr.bin"), "rb").read()
    prg = bytearray(b"\xFF" * (32 * 16384))
    prg[0:len(blob)] = blob
    prg[31 * 16384 + 8192:32 * 16384] = code
    header = bytes([0x4E, 0x45, 0x53, 0x1A, 32, 128, 0x52, 0x08,
                    0, 0, 0, 0, 0, 0, 0, 0])
    open(out, "wb").write(header + bytes(prg) + chr_data)
    print("wrote %s (start screen %d)" % (out, idx))


if __name__ == "__main__":
    main()

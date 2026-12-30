#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_test_text.py -- boot straight to one screen (+ optional text record).

Compiles src/game.c with -DTEST_BOOT so main() just loads TEST_SCREEN and
draws TEST_TEXT, reusing build/gen_blob.bin + art/nes/chr.bin.  Everything
else (engine, blob) is byte-identical to tools/build.py, so screenshots and
memory dumps transfer to the real build.

Usage:
  /usr/bin/python3 tools/mk_test_text.py <screen_idx> <text_id|none> <out.nes>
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
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    idx, tid, out = sys.argv[1], sys.argv[2], sys.argv[3]

    eng_o = os.path.join(BUILD, "engine_test.o")
    g_s = os.path.join(BUILD, "game_text.s")
    g_o = os.path.join(BUILD, "game_text.o")
    code_bin = os.path.join(BUILD, "code_text.bin")
    run(["ca65", "-o", eng_o, os.path.join(SRC, "engine.s")])
    ccmd = ["cc65", "-O", "-DTEST_BOOT", "-DTEST_SCREEN=%s" % idx,
            "-o", g_s, os.path.join(SRC, "game.c")]
    if tid != "none":
        ccmd.insert(2, "-DTEST_TEXT=%s" % tid)
    run(ccmd)
    run(["ca65", "-o", g_o, g_s])
    run(["ld65", "-C", os.path.join(CFG, "engine.cfg"), "-o", code_bin,
         eng_o, g_o, NES_LIB])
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
    print("wrote %s (screen %s text %s)" % (out, idx, tid))


if __name__ == "__main__":
    main()

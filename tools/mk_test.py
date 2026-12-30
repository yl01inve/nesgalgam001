#!/usr/bin/env python3
"""Assemble and link the ExRAM smoke test into build/test_exram.nes."""
import os, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
B = os.path.join(ROOT, 'build')
os.makedirs(B, exist_ok=True)
subprocess.run(['ca65', '-o', os.path.join(B, 'test.o'), os.path.join(ROOT, 'src', 'test_exram.s')], check=True)
subprocess.run(['ld65', '-C', os.path.join(ROOT, 'cfg', 'test.cfg'), '-o', os.path.join(B, 'test_code.bin'), os.path.join(B, 'test.o')], check=True)
code = open(os.path.join(B, 'test_code.bin'), 'rb').read()
assert len(code) == 8 * 1024, len(code)
# PRG 32 x 16K, code in last page
prg = bytearray(32 * 16384)
prg[31 * 16384 + 8192:32 * 16384] = code
# CHR 256 x 4K
chr_ = bytearray(256 * 4096)


def tile(px):  # px = array of 8 values 0..3
    lo = hi = 0
    for v in px:
        lo = (lo << 1) | (v & 1)
        hi = (hi << 1) | ((v >> 1) & 1)
    return bytes([lo] * 0 + [lo]) if False else bytes([lo, hi])


t0 = bytes([0xFF, 0x00] * 8)          # all colour 1
t1 = bytes([0x00, 0xFF] * 8)          # all colour 2
t2 = bytes([0xFF, 0xFF] * 8)          # all colour 3
chr_[0:16] = t0
chr_[16:32] = t1
chr_[32:48] = t2
header = bytes([0x4E, 0x45, 0x53, 0x1A, 32, 128, 0x52, 0x08, 0x00, 0x00, 0x00, 0x00, 0, 0, 0, 0])
open(os.path.join(B, 'test_exram.nes'), 'wb').write(header + bytes(prg) + bytes(chr_))
print('wrote build/test_exram.nes', 16 + len(prg) + len(chr_))

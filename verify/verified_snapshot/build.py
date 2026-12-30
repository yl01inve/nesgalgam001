#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build.py -- assemble nesgalgam001 into a bootable MMC5 ROM.

Inputs
  art/nes/chr.bin          1 MiB CHR ROM (256 x 4 KiB banks, from pack_chr.py)
  art/nes/screens.json     per-screen {win, nt[960], exram[960]}
  art/nes/palette.json     16 global NES colour indices
  art/nes/glyph_map.json   per-window char -> [bank, tile_base]
  src/engine.s, src/game.c 6502 engine + C state machine
  cfg/engine.cfg           cc65/ld65 linker config (code at $E000)

Outputs
  build/nesgalgam001.nes   iNES MMC5 ROM
  build/gen_blob.bin       raw PRG data blob
  build/build_meta.json    offsets / sizes / palette (for the report)

PRG (512 KiB = 32 x 16 KiB):
  banks 0..30  $8000-$BFFF  switchable ($5115)  -> screen data blob
  bank 31      $C000-$FFFF  fixed ($5117=$BE)   -> engine code + vectors

Data blob layout (matches src/engine.s):
  $0000  N*4 bytes  index: off_lo, off_mid, off_hi, win
  ...    records    PackBits(nt 960) + PackBits(exram 960)
  ...    glyph table (window 0..3: cnt LE, cnt x [char LE16, bank, tile])
  ...    16 bytes   global palette copy (table kept in the PRG data bank)

PackBits variant used by engine.s:
  0x00..0x7F : copy (c+1) literal bytes
  0x80..0xFF : repeat next byte (c-0x80)+1 times   (max run/literal = 128)
"""
import json
import os
import struct
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
BUILD = os.path.join(ROOT, "build")
SRC = os.path.join(ROOT, "src")
CFG = os.path.join(ROOT, "cfg")
NES_LIB = "/usr/share/cc65/lib/nes.lib"
NSCREENS_EXPECTED = 296


# ---------------------------------------------------------------- PackBits
def packbits(data):
    data = bytes(data)
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        j = i + 1
        while j < n and data[j] == data[i] and j - i < 128:
            j += 1
        run = j - i
        if run >= 3:
            out.append(0x80 | (run - 1))
            out.append(data[i])
            i = j
        else:
            k = i + 1
            while k < n and k - i < 128:
                if k + 2 < n and data[k] == data[k + 1] == data[k + 2]:
                    break
                k += 1
            out.append(k - i - 1)
            out.extend(data[i:k])
            i = k
    return bytes(out)


def unpackbits(buf, count, start=0):
    """Reference decoder that mirrors the 6502 routine (for verification)."""
    out = bytearray()
    p = start
    while len(out) < count:
        c = buf[p]
        p += 1
        if c < 0x80:
            ln = c + 1
            out.extend(buf[p:p + ln])
            p += ln
        else:
            ln = (c & 0x7F) + 1
            out.extend(bytes([buf[p]]) * ln)
            p += 1
    return bytes(out[:count]), p


# ---------------------------------------------------------------- assemble
def assemble():
    os.makedirs(BUILD, exist_ok=True)
    eng_o = os.path.join(BUILD, "engine.o")
    game_s = os.path.join(BUILD, "game.s")
    game_o = os.path.join(BUILD, "game.o")
    code_bin = os.path.join(BUILD, "code.bin")

    def run(cmd):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stdout + r.stderr)
            raise SystemExit("command failed: " + " ".join(cmd))

    run(["ca65", "-o", eng_o, os.path.join(SRC, "engine.s")])
    run(["cc65", "-O", "-o", game_s, os.path.join(SRC, "game.c")])
    run(["ca65", "-o", game_o, game_s])
    run(["ld65", "-C", os.path.join(CFG, "engine.cfg"), "-o", code_bin,
         eng_o, game_o, NES_LIB])
    code = open(code_bin, "rb").read()
    if len(code) != 8192:
        raise SystemExit("code.bin is %d bytes, expected 8192 ($E000-$FFFF)"
                         % len(code))
    if code[-4:-2] != b"\x00\xe0":
        raise SystemExit("reset vector is not $E000: %s" % code[-6:].hex())
    return code


# ---------------------------------------------------------------- blob
def build_blob(screens, palette, glyph_map):
    n = len(screens)
    if n != NSCREENS_EXPECTED:
        raise SystemExit("screens.json has %d screens, expected %d"
                         % (n, NSCREENS_EXPECTED))
    names = list(screens.keys())          # pack_chr sorted order preserved
    idx_bytes = n * 4

    records = bytearray()
    offsets = []
    for sid in names:
        s = screens[sid]
        if s["win"] not in (0, 1, 2, 3):
            raise SystemExit("%s: bad window %r" % (sid, s["win"]))
        nt = bytes(int(v) & 0xFF for v in s["nt"])
        ex = bytes(int(v) & 0xFF for v in s["exram"])
        if len(nt) != 960 or len(ex) != 960:
            raise SystemExit("%s: nt/exram must be 960 bytes" % sid)
        offsets.append(idx_bytes + len(records))
        records += packbits(nt)
        records += packbits(ex)

    glyph_off = idx_bytes + len(records)
    glyph = bytearray()
    for w in range(4):
        cmap = glyph_map.get(str(w), {})
        items = sorted((int(ord(k)), int(v[0]), int(v[1]))
                       for k, v in cmap.items())
        glyph += struct.pack("<H", len(items))
        for ch, bank, tile in items:
            glyph += struct.pack("<HBB", ch, bank, tile)
    palette_off = glyph_off + len(glyph)

    index = bytearray()
    for i, sid in enumerate(names):
        off = offsets[i]
        index += bytes([off & 0xFF, (off >> 8) & 0xFF, (off >> 16) & 0xFF,
                        screens[sid]["win"]])

    blob = bytes(index) + bytes(records) + bytes(glyph) \
        + bytes(int(c) for c in palette)
    meta = {
        "screens": n,
        "index_off": 0,
        "records_off": idx_bytes,
        "glyph_off": glyph_off,
        "glyph_bytes": len(glyph),
        "glyph_entries": sum(len(v) for v in glyph_map.values()),
        "palette_off": palette_off,
        "packed_screen_bytes": len(records),
        "raw_screen_bytes": n * 1920,
        "blob_bytes": len(blob),
        "first_screen": names[0],
        "last_screen": names[-1],
    }
    return names, blob, offsets, meta


# ---------------------------------------------------------------- verify
def verify_blob(names, blob, offsets, screens):
    """Re-decode every record from the blob and compare with screens.json."""
    fails = 0
    worst = 0
    for i, sid in enumerate(names):
        off = offsets[i]
        win = blob[i * 4 + 3]
        if win != screens[sid]["win"]:
            print("WIN MISMATCH", sid)
            fails += 1
        nt, p = unpackbits(blob, 960, off)
        ex, _ = unpackbits(blob, 960, p)
        a = bytes(int(v) & 0xFF for v in screens[sid]["nt"])
        b = bytes(int(v) & 0xFF for v in screens[sid]["exram"])
        d = max(abs(x - y) for x, y in zip(nt, a))
        d = max(d, max(abs(x - y) for x, y in zip(ex, b)))
        worst = max(worst, d)
        if d != 0:
            fails += 1
            if fails <= 5:
                print("RECORD MISMATCH", sid, "maxdiff", d)
    return fails, worst


# ---------------------------------------------------------------- main
def main():
    screens = json.load(open(os.path.join(NESDIR, "screens.json")))
    palette = json.load(open(os.path.join(NESDIR, "palette.json")))
    glyph_map = json.load(open(os.path.join(NESDIR, "glyph_map.json")))
    chr_data = open(os.path.join(NESDIR, "chr.bin"), "rb").read()
    if len(chr_data) != 1048576:
        raise SystemExit("chr.bin must be 1 MiB, got %d" % len(chr_data))
    if len(palette) != 16:
        raise SystemExit("palette.json must have 16 entries")

    code = assemble()
    names, blob, offsets, meta = build_blob(screens, palette, glyph_map)

    fails, worst = verify_blob(names, blob, offsets, screens)
    print("blob self-verify: records=%d fails=%d worst_diff=%d"
          % (len(names), fails, worst))
    if fails:
        raise SystemExit("blob verification FAILED")

    data_capacity = 31 * 16384
    if len(blob) > data_capacity:
        raise SystemExit("data blob %d bytes exceeds %d (banks 0..30)"
                         % (len(blob), data_capacity))
    open(os.path.join(BUILD, "gen_blob.bin"), "wb").write(blob)

    # --- PRG: blob in banks 0..30, 8 KiB code at top of bank 31 ---
    prg = bytearray(b"\xFF" * (32 * 16384))
    prg[0:len(blob)] = blob
    prg[31 * 16384 + 8192:32 * 16384] = code

    header = bytes([0x4E, 0x45, 0x53, 0x1A,
                    32,        # PRG 32 x 16 KiB = 512 KiB
                    128,       # CHR 128 x 8 KiB = 1 MiB
                    0x52,      # jsnes mapper nibble = 5 (MMC5) + battery bit
                    0x08,      # upper mapper bits = 0
                    0, 0, 0, 0, 0, 0, 0, 0])

    rom = header + bytes(prg) + chr_data
    rom_path = os.path.join(BUILD, "nesgalgam001.nes")
    open(rom_path, "wb").write(rom)
    # convenience copy for tools that expect ./nesgalgam001.nes
    open(os.path.join(ROOT, "nesgalgam001.nes"), "wb").write(rom)

    meta.update({
        "rom": rom_path,
        "rom_bytes": len(rom),
        "prg_bytes": len(prg),
        "chr_bytes": len(chr_data),
        "blob_capacity": data_capacity,
        "prg_banks_used": (len(blob) + 16383) // 16384,
        "code_bytes": len(code),
        "reset_vector": "$E000",
        "palette": [int(c) for c in palette],
    })
    json.dump(meta, open(os.path.join(BUILD, "build_meta.json"), "w"),
              indent=2)
    print("wrote %s (%d bytes)" % (rom_path, len(rom)))
    print("  screens          = %d" % meta["screens"])
    print("  blob_bytes       = %d / %d (banks 0..30)"
          % (meta["blob_bytes"], data_capacity))
    print("  packed_screen    = %d (raw %d)"
          % (meta["packed_screen_bytes"], meta["raw_screen_bytes"]))
    print("  glyph_off/bytes  = %d / %d" % (meta["glyph_off"],
                                             meta["glyph_bytes"]))
    print("  prg_banks_used   = %d" % meta["prg_banks_used"])
    print("  first/last       = %s / %s"
          % (meta["first_screen"], meta["last_screen"]))
    print("STATUS: DONE")


if __name__ == "__main__":
    main()

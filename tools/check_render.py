#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_render.py -- independent screenshot-vs-data render check.

Method (per /tmp/briefA2.txt):
  1. Reconstruct the expected 256x240 *NES colour-number* image straight from
     art/nes/chr.bin + art/nes/screens.json + art/nes/palette.json.  Every
     8x8 tile is decoded with verify_pack.py's untile8 decoder (nespal.py).
  2. Map every screenshot pixel to the nearest 2C02 colour number, using the
     RGB table of the palette the emulator actually rendered with.
  3. Compare tile by tile and report the match rate.

Screenshot must be produced by tools/jsnes_run.mjs with
  --no-clip     (keep the full 256x240 frame; jsnes otherwise blanks the
                 TV-overscan border, which is emulator behaviour, not a bug)
so step 2 is exact.

The *expected* colour numbers are the ground truth from screens.json; the
*observed* colour numbers come only from the screenshot, so this is an
end-to-end check of the ROM.

Usage:
  /usr/bin/python3 tools/check_render.py SHOT.png [--screen cg__beach]
                          [--emu-palette ntsc|nespal] [--min-rate .99]
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nespal import RGB as NESPAL_RGB, untile8  # noqa: E402

# jsnes' built-in NTSC palette (src/ppu/palette-table.js, loadNTSCPalette()).
# Copied here so the check does not depend on the emulator package.  Unlike
# tools/nespal.py this table keeps 0x20 and 0x30 distinct, which is what lets
# the screenshot be decoded back to exact colour numbers.
_JSNES_HEX = """
525252 B40000 A00000 B1003D 740069 00005B 00005F 001840
002F10 084A08 006700 124200 6D2800 000000 000000 000000
C4D5E7 FF4000 DC0E22 FF476B D7009F 680AD7 0019BC 0054B1
006A5B 008C03 00AB00 2C8800 A47200 000000 000000 000000
F8F8F8 FFAB3C FF7981 FF5BC5 FF48F2 DF49FF 476DFF 00B4F7
00E0FF 00E375 03F42B 78B82E E5E218 787878 000000 000000
FFFFFF FFF2BE F8B8B8 F8B8D8 FFB6FF FFC3FF C7D1FF 9ADAFF
88EDF8 83FFDD B8F8B8 F5F8AC FFFFB0 F8D8F8 000000 000000
""".split()
JSNES_RGB = np.array([[int(h[i:i + 2], 16) for i in (0, 2, 4)]
                      for h in _JSNES_HEX], np.float64)

PALETTES = {
    "ntsc": JSNES_RGB,
    # nespal collapses 0x20/0x30 and 0x0D/0x0E/0x0F; colour-number decoding is
    # then ambiguous, so this mode is compared in RGB (see --rgb).
    "nespal": NESPAL_RGB,
}


def load_expected(screen_id, chr_data, screens, palette):
    """Return (expected colour-number image, expected RGB image)."""
    s = screens[screen_id]
    win = int(s["win"])
    nt = s["nt"]
    ex = s["exram"]
    nums = np.zeros((240, 256), np.int64)
    pal = np.asarray(palette, np.int64)
    for ty in range(30):
        for tx in range(32):
            i = ty * 32 + tx
            bank = ex[i] & 0x3F
            tile = int(nt[i])
            off = (win * 64 + bank) * 4096 + tile * 16
            px = untile8(chr_data[off:off + 16]).astype(np.int64)
            pg = (ex[i] >> 6) & 3
            cols = pal[pg * 4:pg * 4 + 4]
            nums[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8] = cols[px]
    rgb = NESPAL_RGB[nums].astype(np.uint8)
    return nums, rgb


def decode_to_numbers(shot, emu_rgb, used):
    """Nearest emu colour for each pixel, folded onto unique RGB values.

    Colour numbers whose RGB is duplicated (e.g. the three blacks) are
    represented by the value that appears in palette.json, so decoding is
    unambiguous."""
    uniq, inv = np.unique(emu_rgb, axis=0, return_inverse=True)
    rep = np.full(len(uniq), -1, np.int64)
    for c in range(len(emu_rgb)):
        u = inv[c]
        if rep[u] == -1 or (c in used and rep[u] not in used):
            rep[u] = c
    flat = shot.reshape(-1, 3).astype(np.float64)
    out = np.empty(flat.shape[0], np.int64)
    step = 1 << 16
    for a in range(0, flat.shape[0], step):
        d = ((flat[a:a + step, None, :] - uniq[None, :, :]) ** 2).sum(2)
        out[a:a + step] = rep[d.argmin(1)]
    return out.reshape(shot.shape[:2])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shot")
    ap.add_argument("--screen", default="cg__beach")
    ap.add_argument("--auto", action="store_true",
                    help="try every screen and verify the best-matching one")
    ap.add_argument("--emu-palette", choices=sorted(PALETTES), default="ntsc")
    ap.add_argument("--rgb", action="store_true",
                    help="compare pixel RGB instead of colour numbers "
                         "(required for --emu-palette nespal)")
    ap.add_argument("--min-rate", type=float, default=1.0)
    args = ap.parse_args()

    screens = json.load(open(os.path.join(NESDIR, "screens.json")))
    palette = json.load(open(os.path.join(NESDIR, "palette.json")))
    chr_data = open(os.path.join(NESDIR, "chr.bin"), "rb").read()
    if args.screen not in screens:
        raise SystemExit("unknown screen %r" % args.screen)

    shot = np.asarray(Image.open(args.shot).convert("RGB"))
    if shot.shape != (240, 256, 3):
        raise SystemExit("screenshot must be 256x240, got %s" % (shot.shape,))

    if args.auto:
        used0 = set(int(c) for c in palette)
        got0 = shot if args.rgb else decode_to_numbers(
            shot, PALETTES[args.emu_palette], used0)
        best = (-1, None)
        for sid in screens:
            ref = load_expected(sid, chr_data, screens, palette)[1 if args.rgb else 0]
            if args.rgb:
                score = int((ref == got0).all(-1).sum())
            else:
                score = int((ref == got0).sum())
            if score > best[0]:
                best = (score, sid)
        print("check_render[auto]: best screen = %s (window %d), score %d/%d"
              % (best[1], screens[best[1]]["win"], best[0], 240 * 256))
        args.screen = best[1]

    exp_nums, exp_rgb = load_expected(args.screen, chr_data, screens, palette)
    used = set(int(c) for c in palette)

    if args.rgb:
        get = exp_rgb
        got = shot
    else:
        get = exp_nums
        got = decode_to_numbers(shot, PALETTES[args.emu_palette], used)

    total = matched = bad_px = 0
    bad_tiles = []
    for ty in range(30):
        for tx in range(32):
            total += 1
            e = get[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8]
            g = got[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8]
            if np.array_equal(e, g):
                matched += 1
            else:
                d = int((e != g).any(-1).sum()) if e.ndim == 3 \
                    else int((e != g).sum())
                bad_px += d
                bad_tiles.append((ty, tx, d))

    rate = matched / total
    print("check_render: screen=%s shot=%s" % (args.screen, args.shot))
    print("  mode    : %s" % ("RGB" if args.rgb
                              else "colour-number (%s palette)" % args.emu_palette))
    print("  tiles   : %d/%d  (%.4f%%)" % (matched, total, rate * 100.0))
    print("  pixels  : %d/%d  (%.4f%%)"
          % (total * 64 - bad_px, total * 64,
             100.0 * (total * 64 - bad_px) / (total * 64)))
    if bad_tiles:
        print("  bad tiles (ty,tx,diff_px): %s%s"
              % (bad_tiles[:20], " ..." if len(bad_tiles) > 20 else ""))
    ok = rate >= args.min_rate
    print("RESULT:", "PASS" if ok else "FAIL", "(need >= %.4f)" % args.min_rate)
    print("STATUS:", "DONE" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

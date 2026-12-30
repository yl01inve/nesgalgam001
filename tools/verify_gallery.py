#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_gallery.py -- end-to-end acceptance for the image-review (gallery).

The gallery is the one part of the ROM that cannot be checked with a golden
screen dump alone, because it deliberately overlays a HUD ("圖片回顧" plus a
"NNN/296" counter) on the top nametable row.  This script therefore:

  1. runs tools/build.py and checks `records=296 fails=0 worst_diff=0`;
  2. drives the *real* ROM in jsnes: press B on the title to enter the
     gallery, navigate to a target index, then dump the PPU nametable
     ($2000-$23BF) and MMC5 ExRAM and compare all 960 tiles with
     screens.json[k] **plus** the predicted HUD overlay (the HUD glyph
     positions are taken from build/build_meta.json, i.e. the same injected
     glyphs the engine reads from the blob header);
  3. walks the gallery with RIGHT from index 0 all the way to 295 and checks
     the full 0..295 sequence (and the wrap back to 0), plus LEFT wrap and
     UP/DOWN +/-10;
  4. writes the four required screenshots to verify/frames/p4/.

usage: /usr/bin/python3 tools/verify_gallery.py
"""
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
BUILD = os.path.join(ROOT, "build")
P4 = os.path.join(ROOT, "verify/frames/p4")
JSNES = "/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js"
TARGETS = [0, 5, 100, 295]
GAL_LABEL = "圖片回顧"


def run(cmd, **kw):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)
    return r


def overlay_glyph(nt, ex, bank, tile, row, col):
    for (r, c, k) in [(row, col, 0), (row, col + 1, 1),
                      (row + 1, col, 2), (row + 1, col + 1, 3)]:
        idx = r * 32 + c
        nt[idx] = int(tile) + k
        ex[idx] = (3 << 6) | int(bank)


def expected_screen(screens, glyph_map, meta, k):
    """screens.json[k] with the gallery HUD overlaid exactly as game.c draws."""
    names = list(screens.keys())
    sid = names[k]
    win = int(screens[sid]["win"])
    nt = [int(v) for v in screens[sid]["nt"]]
    ex = [int(v) for v in screens[sid]["exram"]]
    gal = meta["gallery_glyphs"][str(win)]
    for i, ch in enumerate(GAL_LABEL):
        bank, tile = gal[ch]
        overlay_glyph(nt, ex, bank, tile, 0, 1 + 2 * i)
    counter = "%03d/%03d" % (k, int(meta["screens"]))
    for j, ch in enumerate(counter):
        if ch.isdigit():
            bank, tile = glyph_map[str(win)][ch]
        else:
            bank, tile = gal[ch]
        overlay_glyph(nt, ex, bank, tile, 0, 17 + 2 * j)
    return np.array(nt, int), np.array(ex, int), sid


NODE_PROBE = r"""
import fs from 'fs';
await import('__JSNES__');
const { NES, Controller } = globalThis.jsnes;
const rom = fs.readFileSync(process.argv[2], 'latin1');
const outdir = process.argv[3];
const SIDX = 0x229;
const Btn = n => Controller['BUTTON_' + n];
function mk() { const n = new NES({ onFrame: () => {}, onAudioSample: () => {} }); n.loadROM(rom); return n; }
function run(n, f) { for (let i = 0; i < f; i++) n.frame(); }
function sidx(n) { return n.cpu.mem[SIDX] | (n.cpu.mem[SIDX + 1] << 8); }
function enter() {
  const n = mk();
  run(n, 60);
  n.buttonDown(1, Btn('B')); run(n, 3); n.buttonUp(1, Btn('B')); run(n, 15);
  return n;
}
function press(n, name, wait = 20) {
  n.buttonDown(1, Btn(name)); run(n, 3); n.buttonUp(1, Btn(name)); run(n, wait);
}
function dump(n, path) {
  const b = Buffer.alloc(1920);
  for (let i = 0; i < 960; i++) b[i] = n.ppu.vramMem[0x2000 + i];
  for (let i = 0; i < 960; i++) b[960 + i] = n.mmap.exram[i];
  fs.writeFileSync(path, b);
}
// --- per-target dumps ---
for (const k of __TARGETS__) {
  const n = enter();
  if (k === 295) {
    press(n, 'LEFT', 30);
  } else {
    for (let d = 0; d < Math.floor(k / 10); d++) press(n, 'DOWN');
    for (let r = 0; r < (k % 10); r++) press(n, 'RIGHT');
  }
  run(n, 5);
  dump(n, outdir + '/dump_' + k + '.bin');
  console.log('TARGET ' + k + ' sidx=' + sidx(n) + ' mode=' + n.mmap.exramMode);
}
// --- wrap / step tests ---
let n = enter();
const s0 = sidx(n);
press(n, 'LEFT', 30); const sL = sidx(n);
press(n, 'RIGHT', 30); const sR = sidx(n);
for (let i = 0; i < 10; i++) press(n, 'DOWN');
const sD = sidx(n);
press(n, 'UP', 30); const sU = sidx(n);
console.log('WRAP ' + [s0, sL, sR, sD, sU].join(','));
// --- full walk 0..295 ---
n = enter();
const seen = [sidx(n)];
for (let k = 0; k < 296; k++) { press(n, 'RIGHT', 20); seen.push(sidx(n)); }
const uniq = [...new Set(seen)];
const seqOk = seen.length === 297 && seen.slice(0, 296).every((v, i) => v === i);
fs.writeFileSync(outdir + '/walk.txt', seen.join('\n'));
console.log('WALK uniq=' + uniq.length + ' max=' + Math.max(...uniq) +
            ' seqOk=' + seqOk + ' last=' + seen[seen.length - 1]);
"""


def make_script(k, path):
    """Write a jsnes input script (frame:BTN) to reach gallery index k."""
    lines = ["60:B"]
    f = 100
    if k == 295:
        lines.append("%d:LEFT" % f)
        f += 30
    else:
        for _ in range(k // 10):
            lines.append("%d:DOWN" % f)
            f += 30
        for _ in range(k % 10):
            lines.append("%d:RIGHT" % f)
            f += 30
    shot = f + 40
    open(path, "w").write("\n".join(lines) + "\n")
    return shot


def main():
    fails = 0

    # ---- 1. build ----
    r = run(["/usr/bin/python3", "tools/build.py"])
    out = r.stdout + r.stderr
    ok_build = ("records=296 fails=0 worst_diff=0" in out
                and "STATUS: DONE" in out)
    print("build.py: records=296 fails=0 worst_diff=0",
          "PASS" if ok_build else "FAIL")
    if not ok_build:
        print(out[-2000:])
        print("RESULT: FAIL")
        return 1
    if r.returncode != 0:
        fails += 1

    screens = json.load(open(os.path.join(NESDIR, "screens.json")))
    glyph_map = json.load(open(os.path.join(NESDIR, "glyph_map.json")))
    meta = json.load(open(os.path.join(BUILD, "build_meta.json")))
    names = list(screens.keys())
    if len(names) != 296:
        print("screens.json has %d entries" % len(names))
        fails += 1

    # ---- 2. drive real ROM and dump ----
    os.makedirs(P4, exist_ok=True)
    probe = os.path.join(BUILD, "gallery_probe.mjs")
    node = NODE_PROBE.replace("__JSNES__", JSNES)
    node = node.replace("__TARGETS__", json.dumps(TARGETS))
    open(probe, "w").write(node)
    r = run(["node", probe, "build/nesgalgam001.nes", BUILD])
    print(r.stdout.strip())
    if r.returncode != 0 or "WALK uniq=296" not in r.stdout:
        print("jsnes probe FAILED")
        print(r.stdout[-2000:] + r.stderr[-2000:])
        fails += 1

    # ---- 3. compare each target dump (full 960 tiles, HUD included) ----
    for k in TARGETS:
        ent, eex, sid = expected_screen(screens, glyph_map, meta, k)
        data = np.fromfile(os.path.join(BUILD, "dump_%d.bin" % k),
                           dtype=np.uint8)
        if data.size != 1920:
            print("gallery[%3d] %-24s dump size %d FAIL" % (k, sid, data.size))
            fails += 1
            continue
        dnt = data[:960].astype(int)
        dex = data[960:].astype(int)
        nt_bad = int((dnt != ent).sum())
        ex_bad = int((dex != eex).sum())
        maxd = max(int(np.abs(dnt - ent).max()),
                   int(np.abs(dex - eex).max()))
        ok = (nt_bad == 0 and ex_bad == 0)
        if not ok:
            fails += 1
        print("gallery[%3d] %-24s win %d  nt_bad=%3d ex_bad=%3d maxdiff=%d  %s"
              % (k, sid, screens[sid]["win"], nt_bad, ex_bad, maxd,
                 "PASS" if ok else "FAIL"))

    # ---- 4. navigation assertions (parsed from probe output) ----
    wrap = None
    for line in r.stdout.splitlines():
        if line.startswith("WRAP "):
            wrap = [int(x) for x in line.split()[1].split(",")]
    if wrap != [0, 295, 0, 100, 90]:
        print("wrap/step test: got %r expected [0, 295, 0, 100, 90] FAIL"
              % (wrap,))
        fails += 1
    else:
        print("wrap/step test: 0 --LEFT--> 295 --RIGHT--> 0 "
              "--DOWNx10--> 100 --UP--> 90 PASS")

    walk_ok = False
    for line in r.stdout.splitlines():
        if line.startswith("WALK "):
            walk_ok = ("uniq=296" in line and "seqOk=true" in line
                       and "max=295" in line)
    if not walk_ok:
        fails += 1
    print("walk 0..295:", "PASS" if walk_ok else "FAIL")

    # ---- 5. screenshots ----
    try:
        for k in TARGETS:
            spath = os.path.join(BUILD, "gal_script_%d.txt" % k)
            shot = make_script(k, spath)
            js = run(["node", "tools/jsnes_run.mjs", "build/nesgalgam001.nes",
                      "--frames", str(shot + 10), "--no-clip",
                      "--palette", "nespal", "--script", spath,
                      "--shots", str(shot), "--outdir", P4])
            if js.returncode != 0:
                raise RuntimeError(js.stdout + js.stderr)
            src = os.path.join(P4, "frame_%06d.png" % shot)
            dst = os.path.join(P4, "gallery_%02d.png" % k)
            os.replace(src, dst)
            print("screenshot %s" % dst)
    except Exception as e:  # noqa: BLE001
        print("screenshot generation FAILED:", e)
        fails += 1

    print("SUMMARY: targets=%d walk=%s wrap=%s FAILS=%d"
          % (len(TARGETS), "PASS" if walk_ok else "FAIL",
             "PASS" if wrap == [0, 295, 0, 100, 90] else "FAIL", fails))
    print("RESULT:", "PASS" if fails == 0 else "FAIL")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

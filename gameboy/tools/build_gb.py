#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_gb.py -- build the Game Boy version of nesgalgam001.

Everything is derived from assets that already exist in the repository:
  * art/scenes/<screen>.png      (existing 256x240 composed art)
  * art/font/...bdf              (existing Fusion Pixel 12px font)
  * tools/script_zh.py           (existing Chinese story)
  * art/nes/screens.json         (existing screen id order)
  * art/nes/glyph_map.json       (existing glyph coverage list)

No new artwork is generated.  Existing art is converted to the Game Boy's
160x144, 4-shade (2bpp) BG tile format, and text is rasterised from the
existing BDF font into 8x8 tiles.  To stay inside the DMG's 256-tile BG map
index limit, each screen's 8x8 tiles are reduced to the exact per-screen
budget with a weighted medoid/tile-merge pass (usually changing fewer than
1% of the pixels, and never changing the artwork's composition).

The ROM is a DMG-compatible Game Boy cartridge (MBC5, up to 4 MB, GBDK-2020).
Data is stored in 16 KiB banked chunks starting at bank 8 and read through a
32-bit offset with SWITCH_ROM_MBC5.

Usage:
  python3 gameboy/tools/build_gb.py            # assets + ROM
  python3 gameboy/tools/build_gb.py --no-compile

Requires GBDK-2020 at /opt/gbdk (or $GBDK_HOME), plus python3 + numpy + Pillow.
"""
import argparse
import importlib.util
import json
import os
import struct
import subprocess
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
GBROOT = os.path.dirname(HERE)
ROOT = os.path.dirname(GBROOT)
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)

from pack_chr import Bdf  # noqa: E402

# --- data blob constants (must match src/main.c) ---------------------------
HEADER_SIZE = 64
SCREEN_W = 160
SCREEN_H = 144
TILE_COLS = 20
TILE_ROWS = 18
MAP_STRIDE = 32
MAP_HEIGHT = 18
MAP_BYTES = MAP_STRIDE * MAP_HEIGHT  # 576
TILE_BYTES = 16
DATA_BASE_BANK = 8

GEN = os.path.join(GBROOT, "build", "gen")
BANKDIR = os.path.join(GEN, "banks")
os.makedirs(BANKDIR, exist_ok=True)

# --- 4x4 Bayer ordered dither matrix ----------------------------------------
B4 = np.tile(np.array([[0, 8, 2, 10], [12, 4, 14, 6],
                       [3, 11, 1, 9], [15, 7, 13, 5]], float) / 16.0,
             (36, 40))[:SCREEN_H, :SCREEN_W]


# --- image conversion -------------------------------------------------------
def base_b4_image(sid):
    """Existing scene -> 160x144 4-shade (2bpp) image (4x4 Bayer ordered)."""
    im = Image.open(os.path.join(ROOT, "art/scenes", sid + ".png")).convert("L")
    im = im.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)
    a = np.asarray(im, dtype=float) / 255.0
    # q=0 darkest .. 3 lightest, with local mean preserved by the 4x4 matrix.
    q = np.floor(a * 3.0 + B4).clip(0, 3).astype(np.uint8)
    # GB 2bpp pixel value: 0 = white .. 3 = black (BGP = 0xE4).
    return (3 - q).astype(np.uint8)


# GB 2bpp: each tile is 16 bytes, two bytes per row (low plane, high plane).
def encode_tile(tile):
    out = bytearray(16)
    for y in range(8):
        lo = 0
        hi = 0
        for x in range(8):
            v = int(tile[y, x])
            bit = 7 - x
            lo |= (v & 1) << bit
            hi |= ((v >> 1) & 1) << bit
        out[y * 2] = lo
        out[y * 2 + 1] = hi
    return bytes(out)


def cluster_tiles_in_rows(img, rows, budget):
    """Reduce unique 8x8 tiles in `rows` to <= budget with minimal L1 change.

    Greedy k-median/facility removal on the Hamming/L1 tile distance matrix.
    Tiles that are visually near-identical in the existing artwork get merged
    onto one representative tile.  Returns (new_img, original_unique, changed).
    """
    rows = list(rows)
    coords = [(tx, ty) for ty in rows for tx in range(TILE_COLS)]
    tiles = [img[ty * 8:(ty + 1) * 8, tx * 8:(tx + 1) * 8] for tx, ty in coords]
    keys = [t.tobytes() for t in tiles]
    uniq = []
    umap = {}
    assign = []
    for t, k in zip(tiles, keys):
        ui = umap.get(k)
        if ui is None:
            ui = len(uniq)
            umap[k] = ui
            uniq.append(t)
        assign.append(ui)
    n = len(uniq)
    if n <= budget:
        return img, n, 0

    A = np.array([t.reshape(64) for t in uniq], dtype=np.int16)
    # L1 distance between tile pixel values (0..3): n*n matrix, n <= ~320.
    D = np.abs(A[:, None, :] - A[None, :, :]).sum(axis=2).astype(np.int32)
    w = np.bincount(assign, minlength=n).astype(np.int64)
    active = np.arange(n)
    idx = np.arange(n)
    INF = 10 ** 9
    while active.size > budget:
        sub = D[:, active]
        nearest = sub.argmin(axis=1)
        nv = sub[idx, nearest]
        tmp = sub.copy()
        tmp[idx, nearest] = INF
        second = tmp.argmin(axis=1)
        sv = tmp[idx, second]
        losses = np.bincount(nearest, weights=w * (sv - nv),
                             minlength=active.size)
        active = np.delete(active, int(np.argmin(losses)))
    sub = D[:, active]
    chosen = active[sub.argmin(axis=1)]

    out = img.copy()
    for (tx, ty), ui in zip(coords, assign):
        out[ty * 8:(ty + 1) * 8, tx * 8:(tx + 1) * 8] = uniq[chosen[ui]]
    changed = int((img != out).sum())
    return out, n, changed


def build_screen_variant(img, visible_rows):
    tiles = []
    seen = {}
    map_arr = bytearray(MAP_BYTES)
    for ty in range(TILE_ROWS):
        for tx in range(TILE_COLS):
            tile = img[ty * 8:(ty + 1) * 8, tx * 8:(tx + 1) * 8]
            if ty in visible_rows:
                key = tile.tobytes()
                idx = seen.get(key)
                if idx is None:
                    idx = len(tiles)
                    if idx >= 256:
                        raise OverflowError("more than 256 tiles")
                    seen[key] = idx
                    tiles.append(encode_tile(tile))
                map_arr[ty * MAP_STRIDE + tx] = idx
            else:
                map_arr[ty * MAP_STRIDE + tx] = 0
    return (struct.pack("<H", len(tiles)) + bytes(map_arr) + b"".join(tiles),
            len(tiles))


# --- overlays (text / top bars / dialogue box) -----------------------------
bdf = Bdf(os.path.join(ROOT, "art/font",
                       "fusion-pixel-12px-monospaced-zh_hant.bdf"))
GLYPH_CACHE = {}


def glyph(ch):
    g = GLYPH_CACHE.get(ch)
    if g is None:
        cell = bdf.cell16(ch)
        g = np.full((13, 13), 3, np.uint8)
        sub = cell[3:16, 1:14]
        g[sub > 0] = 0
        GLYPH_CACHE[ch] = g
    return g


def draw_line(buf, x0, y0, text, pitch=13):
    for i, ch in enumerate(text):
        g = glyph(ch)
        h, w = g.shape
        x = x0 + i * pitch
        y = y0
        x2 = min(buf.shape[1], x + w)
        y2 = min(buf.shape[0], y + h)
        if x < x2 and y < y2:
            buf[y:y2, x:x2] = np.minimum(
                buf[y:y2, x:x2], g[:y2 - y, :x2 - x])


def make_frame(buf):
    rows = buf.shape[0] // 8
    tiles = []
    seen = {}
    cells = bytearray(rows * TILE_COLS)
    for r in range(rows):
        for c in range(TILE_COLS):
            t = buf[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
            key = t.tobytes()
            idx = seen.get(key)
            if idx is None:
                idx = len(tiles)
                seen[key] = idx
                tiles.append(encode_tile(t))
            cells[r * TILE_COLS + c] = idx
    return struct.pack("<H", len(tiles)) + bytes(cells) + b"".join(tiles), len(tiles)


def make_top_bar(text=None, left=None, right=None):
    buf = np.full((16, SCREEN_W), 3, np.uint8)
    buf[15, :] = 2  # separator line
    if text is not None:
        draw_line(buf, 4, 1, text)
    if left is not None:
        draw_line(buf, 4, 1, left)
    if right is not None:
        draw_line(buf, SCREEN_W - 4 - len(right) * 13, 1, right)
    return buf


def make_bottom_box(lines=None):
    buf = np.full((32, SCREEN_W), 3, np.uint8)
    buf[0, :] = 2  # separator line
    if lines:
        if lines[0]:
            draw_line(buf, 8, 3, lines[0])
        if len(lines) > 1 and lines[1]:
            draw_line(buf, 8, 16, lines[1])
    return buf


# --- story -----------------------------------------------------------------
def load_story():
    spec = importlib.util.spec_from_file_location(
        "nes_build", os.path.join(TOOLS, "build.py"))
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    screens = json.load(open(os.path.join(ROOT, "art/nes/screens.json")))
    glyph_map = json.load(open(os.path.join(ROOT, "art/nes/glyph_map.json")))
    story = b.build_story(screens, glyph_map)
    return screens, story


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-compile", action="store_true")
    args = ap.parse_args()
    t0 = time.time()

    screens, story = load_story()
    names = list(screens.keys())
    n_screens = len(names)
    n_texts = story["n_texts"]
    print("screens=%d texts=%d programs=%d flow=%d" %
          (n_screens, n_texts, story["n_programs"], len(story["flow"])))

    # --- pre-render all overlay frames and get their tile counts -----------
    text_records = []
    text_tiles = []
    for t in story["text_list"]:
        lines = t["lines"]
        for ln in lines:
            assert len(ln) <= 11, (t["id"], ln)
        rec, nt = make_frame(make_bottom_box(lines))
        assert nt <= 128
        text_records.append(rec)
        text_tiles.append(nt)

    hud_records = []
    hud_tiles = []
    for v in range(100):
        rec, nt = make_frame(make_top_bar(text="好感度 %02d" % v))
        assert nt <= 128
        hud_records.append(rec)
        hud_tiles.append(nt)

    gal_records = []
    gal_tiles = []
    for idx in range(n_screens):
        rec, nt = make_frame(make_top_bar(
            left="圖片回顧", right="%03d/%03d" % (idx, n_screens)))
        assert nt <= 128
        gal_records.append(rec)
        gal_tiles.append(nt)

    hint_rec, hint_tiles = make_frame(make_top_bar(text="按B圖片回顧"))
    blank_bottom_rec, blank_bottom_tiles = make_frame(make_bottom_box())

    top_hud_max = max(hud_tiles)
    top_gal_max = max(gal_tiles)
    print("overlay tiles: text=%d..%d hud_max=%d gallery_max=%d hint=%d" %
          (min(text_tiles), max(text_tiles), top_hud_max, top_gal_max,
           hint_tiles))

    # --- exact per-screen tile budgets --------------------------------------
    # Total tiles on screen = screen tiles + top bar tiles + bottom box tiles
    # must be <= 256 (BG map tile-number limit).  Reserve the maximum overlay
    # size for each screen so every text/affection/gallery frame fits.
    max_text = {}

    def note(sid, tid):
        if tid is None:
            return
        nt = blank_bottom_tiles if tid == 0xFFFF else text_tiles[tid]
        max_text[sid] = max(max_text.get(sid, 0), nt)

    for prog in story["programs"]:
        for beat in prog["beats"]:
            if beat["op"] == "text":
                note(beat["screen_id"], beat["text"])
            elif beat["op"] == "choice":
                note(beat["screen_id"], beat["sel"])
                note(beat["screen_id"], beat["unsel"])

    select_budget = {}
    for sc, ti in zip(story["select_screens"], story["select_texts"]):
        sid = names[sc]
        note(sid, ti)
        select_budget[sid] = 256 - hint_tiles - text_tiles[ti]

    dialog_budget = {}
    for sid in names:
        b = 256 - top_hud_max - max_text.get(sid, 0)
        if sid in select_budget:
            b = min(b, select_budget[sid])
        assert b >= 1, (sid, b)
        dialog_budget[sid] = b
    gallery_budget = 256 - top_gal_max
    print("tile budgets: dialog=%d..%d gallery=%d" %
          (min(dialog_budget.values()), max(dialog_budget.values()),
           gallery_budget))

    # --- assemble blob ------------------------------------------------------
    blob = bytearray(HEADER_SIZE)

    def add(data, align=2):
        if align and len(blob) % align:
            blob.extend(b"\x00" * (align - (len(blob) % align)))
        off = len(blob)
        blob.extend(data)
        return off

    meta = {"screens": [], "texts": [], "hud_max": top_hud_max,
            "gal_max": top_gal_max, "hint_tiles": hint_tiles}

    # 1) screen variants (dialog and gallery) -------------------------------
    dialog_offs = []
    gallery_offs = []
    max_changed_d = 0
    max_changed_g = 0
    for i, sid in enumerate(names):
        base = base_b4_image(sid)
        bd = dialog_budget[sid]
        qd, orig_d, changed_d = cluster_tiles_in_rows(
            base, range(2, 14), bd)
        rec_d, nt_d = build_screen_variant(qd, range(2, 14))
        assert nt_d <= bd, (sid, nt_d, bd)
        dialog_offs.append(add(rec_d))

        qg, orig_g, changed_g = cluster_tiles_in_rows(
            base, range(2, 18), gallery_budget)
        rec_g, nt_g = build_screen_variant(qg, range(2, 18))
        assert nt_g <= gallery_budget, (sid, nt_g, gallery_budget)
        gallery_offs.append(add(rec_g))

        max_changed_d = max(max_changed_d, changed_d)
        max_changed_g = max(max_changed_g, changed_g)
        meta["screens"].append({
            "id": sid,
            "dialog_tiles": nt_d, "dialog_budget": bd,
            "dialog_unique_before": orig_d, "dialog_pixels_changed": changed_d,
            "gallery_tiles": nt_g, "gallery_budget": gallery_budget,
            "gallery_unique_before": orig_g,
            "gallery_pixels_changed": changed_g,
        })
        if (i + 1) % 50 == 0:
            print("  screens %d/%d (%.1fs)" % (i + 1, n_screens,
                                               time.time() - t0))

    # 2) text frames --------------------------------------------------------
    text_offs = [add(rec) for rec in text_records]
    for t, nt in zip(story["text_list"], text_tiles):
        meta["texts"].append({"id": t["id"], "lines": t["lines"],
                              "tiles": nt})

    # 3) top bar frames: affection HUD (00..99), gallery HUD, title hint ---
    hud_offs = [add(rec) for rec in hud_records]
    gal_offs = [add(rec) for rec in gal_records]
    hint_off = add(hint_rec)
    blank_box_off = add(blank_bottom_rec)

    # 4) select tables ------------------------------------------------------
    select_screen_off = add(b"".join(struct.pack("<H", v)
                                     for v in story["select_screens"]), align=2)
    select_text_off = add(b"".join(struct.pack("<H", v)
                                   for v in story["select_texts"]), align=2)

    # 5) tables -------------------------------------------------------------
    screen_tab = bytearray()
    for d, g in zip(dialog_offs, gallery_offs):
        screen_tab += struct.pack("<II", d, g)
    screen_tab_off = add(bytes(screen_tab), align=4)

    text_tab_off = add(b"".join(struct.pack("<I", o) for o in text_offs),
                       align=4)
    hud_tab_off = add(b"".join(struct.pack("<I", o) for o in hud_offs),
                      align=4)
    gal_tab_off = add(b"".join(struct.pack("<I", o) for o in gal_offs),
                      align=4)

    # 6) flow + program table ----------------------------------------------
    flow = bytes(story["flow"])
    flow_off = add(flow, align=2)
    prog_offs = [p["start"] for p in story["programs"]]
    prog_tab = b"".join(struct.pack("<I", flow_off + o) for o in prog_offs)
    prog_tab_off = add(prog_tab, align=4)

    # header ---------------------------------------------------------------
    def put(off, data):
        blob[off:off + len(data)] = data

    put(0, b"GBG1")
    put(4, struct.pack("<H", n_screens))
    put(6, struct.pack("<H", n_texts))
    put(8, struct.pack("<B", story["n_programs"]))
    put(10, struct.pack("<I", screen_tab_off))
    put(14, struct.pack("<I", text_tab_off))
    put(18, struct.pack("<I", prog_tab_off))
    put(22, struct.pack("<I", flow_off))
    put(26, struct.pack("<I", hud_tab_off))
    put(30, struct.pack("<I", gal_tab_off))
    put(34, struct.pack("<I", hint_off))
    put(38, struct.pack("<I", select_screen_off))
    put(42, struct.pack("<I", select_text_off))
    put(46, struct.pack("<I", blank_box_off))

    # pad blob to 16 KiB chunk multiple
    CHUNK = 16384
    n_chunks = (len(blob) + CHUNK - 1) // CHUNK
    blob.extend(b"\x00" * (n_chunks * CHUNK - len(blob)))
    assert DATA_BASE_BANK + n_chunks <= 256, (DATA_BASE_BANK, n_chunks)

    # write chunk binaries + generated INCBIN C files
    for c in range(n_chunks):
        path = os.path.join(BANKDIR, "bank_%03d.bin" % c)
        with open(path, "wb") as fh:
            fh.write(blob[c * CHUNK:(c + 1) * CHUNK])
        cpath = os.path.join(GEN, "bank_%03d.c" % c)
        with open(cpath, "w") as fh:
            fh.write("#pragma bank %d\n" % (DATA_BASE_BANK + c))
            fh.write("#include <gbdk/platform.h>\n")
            fh.write("#include <gbdk/incbin.h>\n")
            fh.write('INCBIN(gbdata_%03d, "%s")\n'
                     % (c, path.replace("\\", "/").replace('"', '\\"')))

    with open(os.path.join(GEN, "gb_assets.h"), "w") as fh:
        fh.write("/* generated by gameboy/tools/build_gb.py */\n")
        fh.write("#ifndef GB_ASSETS_H\n#define GB_ASSETS_H\n")
        fh.write("#define DATA_BASE_BANK %d\n" % DATA_BASE_BANK)
        fh.write("#define DATA_NUM_CHUNKS %d\n" % n_chunks)
        fh.write("#define DATA_BLOB_BYTES %dUL\n" % len(blob))
        fh.write("#define GB_N_SCREENS %d\n" % n_screens)
        fh.write("#define GB_N_TEXTS %d\n" % n_texts)
        fh.write("#define GB_N_PROGRAMS %d\n" % story["n_programs"])
        fh.write("#endif\n")

    meta.update({
        "n_screens": n_screens, "n_texts": n_texts,
        "n_programs": story["n_programs"], "blob_bytes": len(blob),
        "n_chunks": n_chunks, "base_bank": DATA_BASE_BANK,
        "max_bank": DATA_BASE_BANK + n_chunks - 1,
        "select_screens": story["select_screens"],
        "select_texts": story["select_texts"],
        "screens_dialog_max_tiles": max(s["dialog_tiles"]
                                        for s in meta["screens"]),
        "screens_gallery_max_tiles": max(s["gallery_tiles"]
                                         for s in meta["screens"]),
        "dialog_max_pixels_changed": max_changed_d,
        "gallery_max_pixels_changed": max_changed_g,
    })
    with open(os.path.join(GBROOT, "build", "assets_meta.json"), "w") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)

    print("blob=%d bytes, chunks=%d, banks %d..%d" %
          (len(blob), n_chunks, DATA_BASE_BANK, DATA_BASE_BANK + n_chunks - 1))
    print("max tiles: dialog=%d gallery=%d | hud=%d gal_hud=%d" %
          (meta["screens_dialog_max_tiles"],
           meta["screens_gallery_max_tiles"], top_hud_max, top_gal_max))
    print("max pixel changes from tile-budget merge: dialog=%d gallery=%d" %
          (max_changed_d, max_changed_g))

    if not args.no_compile:
        gbdk = os.environ.get("GBDK_HOME", "/opt/gbdk")
        lcc = os.path.join(gbdk, "bin", "lcc")
        if not os.path.exists(lcc):
            raise SystemExit("GBDK lcc not found at " + lcc)
        rom = os.path.join(GBROOT, "build", "nesgalgam001.gb")
        srcs = [os.path.join(GBROOT, "src", "main.c")]
        srcs += [os.path.join(GEN, "bank_%03d.c" % c)
                 for c in range(n_chunks)]
        # lcc does not accept a separate argument after -I; attach it.
        cmd = [lcc, "-Wl-yt0x19", "-Wm-yoA", "-Wm-ynNESGALG001GB",
               "-I" + GEN, "-o", rom] + srcs
        print("compiling with GBDK lcc ...")
        subprocess.run(cmd, check=True)
        # also copy to repository root for easy discovery
        root_rom = os.path.join(ROOT, "nesgalgam001.gb")
        with open(rom, "rb") as fsrc, open(root_rom, "wb") as fdst:
            fdst.write(fsrc.read())
        print("ROM: %s (%d bytes)" % (rom, os.path.getsize(rom)))
        print("ROM: %s" % root_rom)
    print("done in %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()

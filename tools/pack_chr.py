#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pack_chr.py -- MMC5 ExRAM mode-1 CHR packer for nesgalgam001.

Inputs
  art/nes/*.npz        per-screen tiles / nt / pos_pal / palette (global palette)
  art/font/*.bdf       Fusion Pixel 12px (OFL) Traditional Chinese glyphs
  tools/script_zh.py   dialogue (to know which glyphs each screen needs)

Outputs
  art/nes/chr.bin      1 MiB CHR ROM = 256 x 4 KiB banks
  art/nes/screens.json per-screen {win, nt, exram, palette}
  art/nes/glyph_map.json per-window char -> [bank, tile_base]
  art/nes/pack_report.md

Design (see supervisor/state.md)
  * The global palette makes tiles shareable across screens.
  * jsnes MMC5 ExRAM mode 1: bank4k = (chrUpperBits<<6) | (exByte & 0x3f),
    chrUpperBits = $5130 (2 bits) -> 4 windows of 64 banks (256 KiB) each.
    Every tile used by one screen MUST live in that screen's window.
  * Bank 0..G-1 of each window = glyph atlas copy (local only to that window);
    remaining banks = image tiles. Each glyph is 4 tiles (2x2).
  * Palette 3 is reserved for UI text: [backdrop, 0x30, 0x10, 0x0C].
"""
import json
import os
import sys
import math
import importlib.util
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
FONTDIR = os.path.join(ROOT, "art/font")
SCRIPT = os.path.join(ROOT, "tools/script_zh.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nespal import tile8  # noqa: E402

BANK_BYTES = 4096
TILES_PER_BANK = 256
GLYPHS_PER_BANK = 64           # 4 tiles each
NWIN = 4
CAP = 64                       # banks per window

UI_CHARS = set("開始遊戲圖片回顧離開好感度繼續下一頁上一頁選單讀取存檔設定"
               "台灣高校戀愛物語結局路線角色完成度按A按B返回目錄")

# Gallery overlay needs these in every window (title hint + HUD)
GAL_CHARS = set("按B圖片回顧/")

# Every screen in a window needs these so the engine can draw the affection
# read-out (digits + label) and the choice cursor on any route screen.
GLOBAL_EXTRA = set("0123456789▶●好感度")

# --------------------------------------------------------------------------- #
# font
# --------------------------------------------------------------------------- #
class Bdf:
    def __init__(self, path):
        self.g = {}
        self.ascent = 12
        enc = None
        bm = None
        bbx = None
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("ENCODING"):
                    enc = int(line.split()[1])
                elif line.startswith("BBX"):
                    bbx = [int(v) for v in line.split()[1:]]
                elif line.startswith("BITMAP"):
                    bm = []
                elif line.startswith("ENDCHAR"):
                    if enc is not None and bbx is not None:
                        self.g[enc] = (bbx, bm)
                    bm = None
                elif line.startswith("FONT_ASCENT"):
                    self.ascent = int(line.split()[1])
                elif bm is not None:
                    bm.append(line.strip())

    def cell16(self, ch):
        a = np.zeros((16, 16), np.uint8)
        if ord(ch) not in self.g:
            return a
        (w, h, x, y), rows = self.g[ord(ch)]
        for r, hexrow in enumerate(rows):
            if not hexrow:
                continue
            v = int(hexrow, 16)
            nbits = len(hexrow) * 4
            for c in range(w):
                if (v >> (nbits - 1 - c)) & 1:
                    yy = 2 + self.ascent - (y + h) + r
                    xx = 2 + x + c
                    if 0 <= yy < 16 and 0 <= xx < 16:
                        a[yy, xx] = 1
        return a


def glyph_tiles(cell):
    """16x16 0/1 -> 4 CHR tiles [TL, TR, BL, BR].

    1px white strokes (index 1) with a 1px black outline (index 2) so the text
    stays thin and readable on any background.  The old down-right drop shadow
    became a white-on-white ghost once palette 3 turned all-white, so it is
    replaced by a neutral (black) outline instead.
    """
    body = cell.astype(bool)
    ring = np.zeros((16, 16), bool)
    for dy, dx in ((-1, -1), (-1, 0), (-1, 1), (0, -1),
                   (0, 1), (1, -1), (1, 0), (1, 1)):
        r = np.zeros((16, 16), bool)
        ys, xs = slice(max(0, dy), 16 + min(0, dy)), slice(max(0, dx), 16 + min(0, dx))
        ys2, xs2 = slice(max(0, -dy), 16 + min(0, -dy)), slice(max(0, -dx), 16 + min(0, -dx))
        r[ys, xs] = body[ys2, xs2]
        ring |= r
    out = np.zeros((16, 16), np.uint8)
    out[ring] = 2
    out[body] = 1
    tiles = []
    for by in (0, 8):
        for bx in (0, 8):
            tiles.append(tile8(out[by:by + 8, bx:bx + 8]))
    return tiles  # order TL,TR,BL,BR


# --------------------------------------------------------------------------- #
# script -> screen -> needed glyphs
# --------------------------------------------------------------------------- #
def load_script():
    spec = importlib.util.spec_from_file_location("script_zh", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def screen_id_of(beat):
    if "cg" in beat:
        k = beat["cg"]
        if k.startswith("cg_"):
            k = k[3:]
        return "cg__" + k
    if "bg" in beat and "ch" in beat:
        return "{}__{}_{}__{}".format(beat["bg"], beat["ch"],
                                      beat.get("expr", "smile"),
                                      beat.get("pos", "c"))
    return None


def build_screen_chars(mod):
    """screen id -> set of chars shown while that screen is on."""
    m = {}
    def add(sid, s, who=None):
        if sid is None:
            return
        t = m.setdefault(sid, set())
        for c in s or "":
            if c.strip():
                t.add(c)
        if who:
            for c in who:
                if c.strip():
                    t.add(c)
    for beats in [mod.ALONE] + list(mod.ROUTES.values()) + list(mod.ENDING.values()):
        cur = None
        for b in beats:
            sid = screen_id_of(b)
            if sid:
                cur = sid
            if "text" in b:
                add(cur, b["text"], b.get("who"))
            if "choice" in b:
                for lab, _ in b["choice"]:
                    add(cur, lab)
    # global UI / title / names / locations on every screen that uses them
    for k, v in mod.CHARS.items():
        for c in v["name"] + v["title"]:
            if c.strip():
                for sid in m:
                    m[sid].add(c)
    # digits / cursor / affection label must exist in every window.
    for sid in m:
        m[sid] |= GLOBAL_EXTRA
    return m, mod


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    mod = load_script()
    scr_chars, _ = build_screen_chars(mod)
    bdf = Bdf(os.path.join(FONTDIR,
                           "fusion-pixel-12px-monospaced-zh_hant.bdf"))

    # load screens
    files = sorted(f for f in os.listdir(NESDIR) if f.endswith(".npz"))
    scr = {}
    for f in files:
        z = np.load(os.path.join(NESDIR, f))
        sid = f[:-4]
        tiles = [z["tiles"][i].tobytes() for i in range(len(z["tiles"]))]
        scr[sid] = {
            "tiles": tiles,
            "nt": z["nt"].astype(np.uint16),
            "pos_pal": z["pos_pal"].astype(np.uint8),
            "chars": scr_chars.get(sid, set()),
        }
    ids = sorted(scr)
    print("screens", len(ids))

    # initial windows: group by character route
    def init_win(sid):
        if sid.startswith("cg__") or sid == "title":
            return 0
        ch = sid.split("__", 1)[1].split("_", 1)[0]
        return {"yizhen": 0, "yutong": 1, "xinyan": 1,
                "yuqing": 2, "xiaozhu": 2, "zhihan": 3}[ch]

    win = {sid: init_win(sid) for sid in ids}

    from collections import Counter
    tcount = [Counter() for _ in range(NWIN)]
    ccount = [Counter() for _ in range(NWIN)]
    ccount[0].update(UI_CHARS)   # menus/gallery live in window 0
    # Reserve gallery glyphs in every window so inject_gallery_glyphs never crosses a bank
    for w in range(NWIN):
        ccount[w].update(GAL_CHARS)
    for sid in ids:
        w = win[sid]
        tcount[w].update(scr[sid]["tiles"])
        ccount[w].update(scr[sid]["chars"])

    def gbanks(w):
        return max(1, math.ceil(len(ccount[w]) / GLYPHS_PER_BANK))

    def total(w):
        return math.ceil(len(tcount[w]) / TILES_PER_BANK) + gbanks(w)

    def move(sid, src, dst):
        win[sid] = dst
        for t in scr[sid]["tiles"]:
            tcount[src][t] -= 1
            if tcount[src][t] == 0:
                del tcount[src][t]
            tcount[dst][t] += 1
        for c in scr[sid]["chars"]:
            ccount[src][c] -= 1
            if ccount[src][c] == 0:
                del ccount[src][c]
            ccount[dst][c] += 1

    for it in range(3000):
        tot = [total(w) for w in range(NWIN)]
        over = [w for w in range(NWIN) if tot[w] > CAP]
        if not over:
            break
        src = max(over, key=lambda w: tot[w])
        best = None
        for sid in [s for s in ids if win[s] == src]:
            st = set(scr[sid]["tiles"])
            sc = scr[sid]["chars"]
            red = sum(1 for t in st if tcount[src][t] == 1)
            for dst in range(NWIN):
                if dst == src:
                    continue
                add = sum(1 for t in st if t not in tcount[dst])
                new_dst = (math.ceil((len(tcount[dst]) + add) / TILES_PER_BANK)
                           + max(1, math.ceil(len(set(ccount[dst]) | sc) / GLYPHS_PER_BANK)))
                if new_dst > CAP:
                    continue
                score = new_dst
                if best is None or score < best[0]:
                    best = (score, sid, dst, red)
        if best is None:
            print("WARNING: cannot balance; windows", tot)
            break
        move(best[1], src, best[2])

    print("after balancing:", {w: (math.ceil(len(tcount[w]) / TILES_PER_BANK),
                                   gbanks(w), total(w)) for w in range(NWIN)})

    # ---------- pack ----------
    CHR = bytearray(NWIN * 64 * BANK_BYTES)
    screens_out = {}
    glyph_map = {}

    for w in range(NWIN):
        tiles = set(tcount[w])
        chars = set(ccount[w])
        gb = max(1, math.ceil(len(chars) / GLYPHS_PER_BANK))
        # glyph atlas
        glyph_chars = sorted(c for c in chars if ord(c) in bdf.g)
        gmap = {}
        gtiles = []
        for i, c in enumerate(glyph_chars):
            ts = glyph_tiles(bdf.cell16(c))
            gmap[c] = [i // GLYPHS_PER_BANK, (i % GLYPHS_PER_BANK) * 4]
            gtiles.extend(ts)
        # pad glyph area
        need = gb * TILES_PER_BANK
        while len(gtiles) < need:
            gtiles.append(b"\x00" * 16)
        glyph_blob = b"".join(gtiles[:need])

        # image tiles
        ordered = sorted(tiles)
        img_blob = b"".join(ordered)
        pos = {}
        for i, t in enumerate(ordered):
            pos[t] = (i // TILES_PER_BANK, i % TILES_PER_BANK)

        base = gb  # first image bank index in this window
        for i, t in enumerate(ordered):
            bank_in_win = base + i // TILES_PER_BANK
            assert bank_in_win < CAP, "window overflow"
        # write into CHR window slice
        off = w * 64 * BANK_BYTES
        # glyph banks first
        CHR[off:off + len(glyph_blob)] = glyph_blob
        # image banks after glyph banks
        img_off = off + gb * BANK_BYTES
        CHR[img_off:img_off + len(img_blob)] = img_blob
        glyph_map[w] = gmap

        # per-screen data
        for sid in ids:
            if win[sid] != w:
                continue
            s = scr[sid]
            nt = np.zeros(960, np.uint8)
            ex = np.zeros(960, np.uint8)
            for i in range(960):
                t = s["tiles"][int(s["nt"][i])]
                bk, toff = pos[t]
                bank_in_win = base + bk
                nt[i] = toff
                ex[i] = ((int(s["pos_pal"][i]) & 3) << 6) | (bank_in_win & 0x3F)
            screens_out[sid] = {
                "win": w,
                "nt": nt.tolist(),
                "exram": ex.tolist(),
            }
        print("window", w, "glyphs", len(glyph_chars), "gbanks", gb,
              "img tiles", len(ordered), "ibanks", math.ceil(len(ordered) / 256),
              "total", gb + math.ceil(len(ordered) / 256))

    with open(os.path.join(NESDIR, "chr.bin"), "wb") as f:
        f.write(bytes(CHR))
    with open(os.path.join(NESDIR, "screens.json"), "w") as f:
        json.dump(screens_out, f)
    with open(os.path.join(NESDIR, "glyph_map.json"), "w") as f:
        json.dump(glyph_map, f, ensure_ascii=False)

    # palette is global; verify all npz agree
    pal = None
    for f in files:
        p = [int(v) for v in np.load(os.path.join(NESDIR, f))["palette"]]
        if pal is None:
            pal = p
        assert pal == p, "palette mismatch " + f
    with open(os.path.join(NESDIR, "palette.json"), "w") as f:
        json.dump(pal, f)

    # report
    lines = ["# pack_chr report", "",
             "chr.bin size = %d bytes (%d banks x 4 KiB)" % (len(CHR), len(CHR) // 4096),
             "global palette = %s" % pal,
             "windows = %d, cap = %d banks/window" % (NWIN, CAP), ""]
    tot = 0
    for w in range(NWIN):
        ib = math.ceil(len(tcount[w]) / TILES_PER_BANK)
        chars = set(ccount[w])
        gb = max(1, math.ceil(len(chars) / GLYPHS_PER_BANK))
        t = ib + gb
        tot += t
        n = sum(1 for sid in ids if win[sid] == w)
        lines.append("- window %d: screens=%d glyphs=%d gbanks=%d ibanks=%d total=%d"
                     % (w, n, len([c for c in chars if ord(c) in bdf.g]), gb, ib, t))
    lines += ["", "total banks used = %d / %d" % (tot, NWIN * CAP),
              "screens = %d" % len(ids)]
    with open(os.path.join(NESDIR, "pack_report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("STATUS: DONE")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build.py -- assemble nesgalgam001 into a bootable MMC5 ROM.

Inputs
  art/nes/chr.bin          1 MiB CHR ROM (256 x 4 KiB banks, from pack_chr.py)
  art/nes/screens.json     per-screen {win, nt[960], exram[960]}
  art/nes/palette.json     16 global NES colour indices
  art/nes/glyph_map.json   per-window char -> [bank, tile_base]
  tools/script_zh.py       dialogue / routes / endings (drives text + flow)
  src/engine.s, src/game.c 6502 engine + C state machine
  cfg/engine.cfg           cc65/ld65 linker config (code at $E000)

Outputs
  build/nesgalgam001.nes   iNES MMC5 ROM
  build/gen_blob.bin       raw PRG data blob
  build/build_meta.json    offsets / sizes / palette (for the report)

PRG (512 KiB = 32 x 16 KiB):
  banks 0..30  $8000-$BFFF  switchable ($5115)  -> data blob
  bank 31      $C000-$FFFF  fixed ($5117=$BE)   -> engine + game code

Data blob layout (matches src/engine.s):
  $0000  3 bytes   text table offset (LE 24-bit)
  $0003  3 bytes   flow program-table offset (LE 24-bit)
  $0006  2 bytes   number of text records (LE)
  $0008  1 byte    number of flow programs
  $000E  2 bytes   title screen index (LE)
  $0010  80 bytes  digit glyphs: win x digit x [bank,tile]
  $0060  24 bytes  label glyphs: win x "好感度" x [bank,tile]
  $0078  8 bytes   cursor glyphs: win x [bank,tile]
  $0080  N*4 bytes index: off_lo, off_mid, off_hi, win
  ...    records    PackBits(nt 960) + PackBits(exram 960)
  ...    glyph table (window 0..3: cnt LE, cnt x [char LE16, bank, tile])
  ...    text table (fixed 64-byte records)
  ...    program table (12 x 3-byte offsets into flow)
  ...    flow bytecode
  ...    16 bytes   global palette copy

Text record (64 bytes, fixed): win, nlines, then per line
  nchars + nchars x [bank, tile_base].

Flow bytecode:
  0x00 END
  0x01 TEXT   : u16 screen, u16 text_id (0xFFFF = no text)
  0x02 CHOICE : u16 screen, u16 sel_text, u16 unsel_text,
                u8 whom, u8 deltaA, u8 deltaB

PackBits variant used by engine.s:
  0x00..0x7F : copy (c+1) literal bytes
  0x80..0xFF : repeat next byte (c-0x80)+1 times   (max run/literal = 128)
"""
import importlib.util
import json
import os
import re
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

HEADER = 224
RECSIZE = 64
MAXLINE = 15
GIRLS = ["yizhen", "yutong", "xinyan", "yuqing", "xiaozhu", "zhihan"]
# Gallery overlay glyphs injected into every window's free glyph-atlas slots:
#   index 0..5 = "按B圖片回顧" (title hint)
#   index 2..5 = "圖片回顧"   (gallery title)
#   index 6    = "/"          (used by the "NNN/296" counter)
GAL_CHARS = "按B圖片回顧/"
GAL_HDR_OFF = 128          # gallery table at blob-header offset 0x0080
GAL_HDR_BYTES = 56         # 4 windows x 7 chars x [bank, tile]
NSCREEN_HDR_OFF = 184      # u16 screen count at blob-header offset 0x00B8
# Character-select table at blob-header offset 0x00C0 (index table moves to
# 0x00E0): 6 x u16 representative screen index, then 6 x u16 name text id.
SELECT_HDR_OFF = 192
SELECT_HDR_BYTES = 24
NPICK = 6


def u16(v):
    return bytes([v & 0xFF, (v >> 8) & 0xFF])


def u24(v):
    return bytes([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF])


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


def _load_pack_chr():
    spec = importlib.util.spec_from_file_location(
        "pack_chr", os.path.join(ROOT, "tools", "pack_chr.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inject_gallery_glyphs(chr_data, glyph_map):
    """Append GAL_CHARS to each window's unused glyph-atlas slots.

    pack_chr.py only guarantees digits / cursor / 好感度 in every window, but
    the gallery overlay is drawn over screens from all four windows, so the
    label glyphs must exist everywhere.  pack_chr pads each window's glyph
    atlas with zero tiles; we overwrite the first free slot(s) for our glyphs
    and return their (bank, tile) positions.  art/nes/chr.bin is *not*
    modified -- only the copy that goes into the ROM.
    """
    mod = _load_pack_chr()
    bdf = mod.Bdf(os.path.join(mod.FONTDIR,
                   "fusion-pixel-12px-monospaced-zh_hant.bdf"))
    chr_data = bytearray(chr_data)
    table = []
    for w in range(4):
        gm = glyph_map[str(w)]
        # If pack_chr already reserved gallery glyphs, reuse existing positions
        if all(ch in gm for ch in GAL_CHARS):
            for ch in GAL_CHARS:
                b, t = gm[ch]
                table.append((int(b), int(t)))
            continue
        n = len(gm)
        if n + len(GAL_CHARS) > ((n // 64) + 1) * 64:
            raise SystemExit("gallery glyphs would cross a CHR bank (win %d)"
                             % w)
        for j, ch in enumerate(GAL_CHARS):
            if ord(ch) not in bdf.g:
                raise SystemExit("gallery glyph %r missing from font" % ch)
            idx = n + j
            bank = idx // 64
            tile = (idx % 64) * 4
            off = (w * 64 + bank) * 4096 + tile * 16
            if chr_data[off:off + 64] != b"\x00" * 64:
                raise SystemExit("gallery slot win %d idx %d is not free"
                                 % (w, idx))
            for k, t in enumerate(mod.glyph_tiles(bdf.cell16(ch))):
                chr_data[off + k * 16:off + (k + 1) * 16] = t
            table.append((bank, tile))
    return bytes(chr_data), table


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
    run(["ld65", "-C", os.path.join(CFG, "engine.cfg"), "-m",
         os.path.join(BUILD, "map.txt"), "-o", code_bin,
         eng_o, game_o, NES_LIB])
    code = open(code_bin, "rb").read()
    if len(code) != 8192:
        raise SystemExit("code.bin is %d bytes, expected 8192 ($E000-$FFFF)"
                         % len(code))
    if code[-4:-2] != b"\x00\xe0":
        raise SystemExit("reset vector is not $E000: %s" % code[-6:].hex())
    return code


# ---------------------------------------------------------------- story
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


def load_script():
    path = os.path.join(ROOT, "tools/script_zh.py")
    spec = importlib.util.spec_from_file_location("script_zh", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_story(screens, glyph_map):
    """Turn script_zh.py into a text table + flow bytecode."""
    mod = load_script()
    names = list(screens.keys())
    sid2idx = {s: i for i, s in enumerate(names)}
    win_of = {s: int(screens[s]["win"]) for s in names}
    if "title" not in sid2idx:
        raise SystemExit("no 'title' screen in screens.json")

    texts = []
    tindex = {}

    def intern(win, lines):
        lines = [l[:MAXLINE] for l in lines]
        key = (win, tuple(lines))
        if key in tindex:
            return tindex[key]
        tid = len(texts)
        tindex[key] = tid
        texts.append((win, lines))
        return tid

    def mk_lines(who, text):
        parts = text.split("/")
        l1 = parts[0]
        l2 = parts[1] if len(parts) > 1 else ""
        if who:
            l1 = who + "：" + l1
        return [l1, l2]

    flow = bytearray()
    prog_offsets = []
    programs = []

    def emit_program(beats, girl, kind):
        start = len(flow)
        rec = []
        cur = None
        for b in beats:
            sid = screen_id_of(b)
            if sid:
                cur = sid
            if "end" in b:
                flow.append(0x00)
                rec.append({"op": "end"})
                continue
            if "choice" in b:
                labels = [lab for lab, _ in b["choice"]]
                deltas = [int(list(d.values())[0]) for _, d in b["choice"]]
                whom = GIRLS.index(girl)
                win = win_of[cur]
                sel = intern(win, ["▶" + labels[0], labels[1]])
                unsel = intern(win, [labels[0], "▶" + labels[1]])
                flow.append(0x02)
                flow.extend(u16(sid2idx[cur]) + u16(sel) + u16(unsel))
                flow.extend(bytes([whom, deltas[0] & 0xFF, deltas[1] & 0xFF]))
                rec.append({"op": "choice", "screen": sid2idx[cur],
                            "screen_id": cur, "sel": sel, "unsel": unsel,
                            "whom": whom, "dA": deltas[0], "dB": deltas[1]})
            else:
                if cur is None:
                    flow.append(0x00)
                    rec.append({"op": "end"})
                    continue
                if "text" in b:
                    tid = intern(win_of[cur], mk_lines(b.get("who"),
                                                       b["text"]))
                else:
                    tid = 0xFFFF
                flow.append(0x01)
                flow.extend(u16(sid2idx[cur]) + u16(tid))
                rec.append({"op": "text", "screen": sid2idx[cur],
                            "screen_id": cur, "text": tid})
        flow.append(0x00)
        programs.append({"prog": len(programs), "girl": girl, "kind": kind,
                         "start": start, "beats": rec})
        return start

    for girl in GIRLS:
        prog_offsets.append(emit_program(mod.ROUTES[girl], girl, "route"))
    for girl in GIRLS:
        prog_offsets.append(emit_program(mod.ENDING[girl], girl, "ending"))

    # --- character-select table: one representative portrait per girl ---
    # The title screen becomes a girl picker: LEFT/RIGHT walks the 6 routes so
    # the player (and the auto-play demo) can actually choose a heroine instead
    # of being locked to route 0.  Each entry points at a composed portrait
    # screen plus a 2-line name/title text record drawn in that window.
    select_screens = []
    select_texts = []
    for girl in GIRLS:
        sid = "class__%s_smile__c" % girl
        if sid not in sid2idx:
            raise SystemExit("select screen missing: %s" % sid)
        win = win_of[sid]
        info = mod.CHARS.get(girl, {})
        lines = [info.get("name", girl), info.get("title", "")]
        for line in lines:
            for ch in line:
                if ch not in glyph_map[str(win)]:
                    raise SystemExit("select text char %r missing win %d"
                                     % (ch, win))
        select_screens.append(sid2idx[sid])
        select_texts.append(intern(win, lines))

    # --- serialise text records (fixed 64 bytes) ---
    textblob = bytearray()
    for win, lines in texts:
        nonempty = [l for l in lines if l]
        rec = bytearray([win, len(nonempty)])
        gm = glyph_map[str(win)]
        for l in nonempty:
            rec.append(len(l))
            for ch in l:
                if ch not in gm:
                    raise SystemExit("text char %r not in window %d glyphs"
                                     % (ch, win))
                b, t = gm[ch]
                rec.append(int(b))
                rec.append(int(t))
        if len(rec) > RECSIZE:
            raise SystemExit("text record too long: %r" % (lines,))
        rec += bytes(RECSIZE - len(rec))
        textblob += rec

    # --- program table ---
    progtab = bytearray()
    for off in prog_offsets:
        progtab += u24(off)

    # --- per-window glyph header tables ---
    digits = bytearray(80)
    label = bytearray(24)
    cursor = bytearray(8)
    for w in range(4):
        gm = glyph_map[str(w)]
        for d in range(10):
            b, t = gm[str(d)]
            digits[w * 20 + d * 2] = int(b)
            digits[w * 20 + d * 2 + 1] = int(t)
        for i, ch in enumerate("好感度"):
            b, t = gm[ch]
            label[w * 6 + i * 2] = int(b)
            label[w * 6 + i * 2 + 1] = int(t)
        b, t = gm["▶"]
        cursor[w * 2] = int(b)
        cursor[w * 2 + 1] = int(t)

    return {
        "text": bytes(textblob),
        "progtab": bytes(progtab),
        "flow": bytes(flow),
        "n_texts": len(texts),
        "n_programs": len(prog_offsets),
        "digits": bytes(digits),
        "label": bytes(label),
        "cursor": bytes(cursor),
        "title_idx": sid2idx["title"],
        "text_list": [{"id": i, "win": w, "lines": l}
                      for i, (w, l) in enumerate(texts)],
        "programs": programs,
        "select_screens": select_screens,
        "select_texts": select_texts,
    }


# ---------------------------------------------------------------- blob
def build_blob(screens, palette, glyph_map, story):
    n = len(screens)
    if n != NSCREENS_EXPECTED:
        raise SystemExit("screens.json has %d screens, expected %d"
                         % (n, NSCREENS_EXPECTED))
    names = list(screens.keys())          # pack_chr insertion order preserved
    idx_off = HEADER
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
        offsets.append(idx_off + idx_bytes + len(records))
        records += packbits(nt)
        records += packbits(ex)

    glyph_off = idx_off + idx_bytes + len(records)
    glyph = bytearray()
    for w in range(4):
        cmap = glyph_map.get(str(w), {})
        items = sorted((int(ord(k)), int(v[0]), int(v[1]))
                       for k, v in cmap.items())
        glyph += struct.pack("<H", len(items))
        for ch, bank, tile in items:
            glyph += struct.pack("<HBB", ch, bank, tile)

    text_off = glyph_off + len(glyph)
    textblob = story["text"]
    progtab_off = text_off + len(textblob)
    progtab = bytearray(story["progtab"])
    flow_off = progtab_off + len(progtab)
    # store absolute blob offsets in the program table (engine reads them raw)
    for i in range(story["n_programs"]):
        p = i * 3
        rel = progtab[p] | (progtab[p + 1] << 8) | (progtab[p + 2] << 16)
        progtab[p:p + 3] = u24(flow_off + rel)
    flow = story["flow"]
    palette_off = flow_off + len(flow)

    index = bytearray()
    for i, sid in enumerate(names):
        off = offsets[i]
        index += bytes([off & 0xFF, (off >> 8) & 0xFF, (off >> 16) & 0xFF,
                        screens[sid]["win"]])

    header = bytearray(HEADER)
    header[0:3] = u24(text_off)
    header[3:6] = u24(progtab_off)
    header[6:8] = u16(story["n_texts"])
    header[8] = story["n_programs"]
    header[10:14] = b"NG01"
    header[14:16] = u16(story["title_idx"])
    header[16:96] = story["digits"]
    header[96:120] = story["label"]
    header[120:128] = story["cursor"]
    header[GAL_HDR_OFF:GAL_HDR_OFF + GAL_HDR_BYTES] = story["gallery_table"]
    header[NSCREEN_HDR_OFF:NSCREEN_HDR_OFF + 2] = u16(story["n_screens"])
    sel = bytearray()
    for v in story["select_screens"]:
        sel += u16(v)
    for v in story["select_texts"]:
        sel += u16(v)
    header[SELECT_HDR_OFF:SELECT_HDR_OFF + SELECT_HDR_BYTES] = sel

    blob = (bytes(header) + bytes(index) + bytes(records) + bytes(glyph)
            + textblob + bytes(progtab) + flow
            + bytes(int(c) for c in palette))
    meta = {
        "screens": n,
        "header_bytes": HEADER,
        "index_off": idx_off,
        "records_off": idx_off + idx_bytes,
        "glyph_off": glyph_off,
        "glyph_bytes": len(glyph),
        "glyph_entries": sum(len(v) for v in glyph_map.values()),
        "text_off": text_off,
        "text_bytes": len(textblob),
        "n_texts": story["n_texts"],
        "progtab_off": progtab_off,
        "progtab_bytes": len(progtab),
        "flow_off": flow_off,
        "flow_bytes": len(flow),
        "n_programs": story["n_programs"],
        "title_idx": story["title_idx"],
        "gallery_hdr_off": GAL_HDR_OFF,
        "gallery_hdr_bytes": GAL_HDR_BYTES,
        "gallery_chars": GAL_CHARS,
        "n_screens_hdr_off": NSCREEN_HDR_OFF,
        "select_hdr_off": SELECT_HDR_OFF,
        "select_hdr_bytes": SELECT_HDR_BYTES,
        "select_screens": list(story["select_screens"]),
        "select_texts": list(story["select_texts"]),
        "palette_off": palette_off,
        "packed_screen_bytes": len(records),
        "raw_screen_bytes": n * 1920,
        "blob_bytes": len(blob),
        "first_screen": names[0],
        "last_screen": names[-1],
    }
    return names, blob, offsets, meta


# ---------------------------------------------------------------- verify
def verify_blob(names, blob, offsets, screens, meta):
    """Re-decode every record from the blob and compare with screens.json."""
    fails = 0
    worst = 0
    for i, sid in enumerate(names):
        off = offsets[i]
        win = blob[HEADER + i * 4 + 3]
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

    # --- text table self-check ---
    t_off = meta["text_off"]
    for tid in range(meta["n_texts"]):
        base = t_off + tid * RECSIZE
        win = blob[base]
        nlines = blob[base + 1]
        p = base + 2
        if win > 3 or nlines > 2:
            print("TEXT HEADER BAD", tid, win, nlines)
            fails += 1
            continue
        for _ in range(nlines):
            nc = blob[p]
            p += 1
            for _ in range(nc):
                bank = blob[p]
                tile = blob[p + 1]
                p += 2
                if bank > 63 or tile > 252 or (tile & 3):
                    print("TEXT GLYPH BAD", tid, bank, tile)
                    fails += 1

    # --- character-select table self-check ---
    so = meta["select_hdr_off"]
    for i in range(NPICK):
        si = blob[so + i * 2] | (blob[so + i * 2 + 1] << 8)
        ti = blob[so + 12 + i * 2] | (blob[so + 12 + i * 2 + 1] << 8)
        if si >= meta["screens"]:
            print("SELECT SCREEN BAD", i, si)
            fails += 1
        if ti >= meta["n_texts"]:
            print("SELECT TEXT BAD", i, ti)
            fails += 1

    # --- flow self-check ---
    ft = meta["progtab_off"]
    for prog in range(meta["n_programs"]):
        o = ft + prog * 3
        q = blob[o] | (blob[o + 1] << 8) | (blob[o + 2] << 16)
        steps = 0
        while steps < 4096:
            steps += 1
            op = blob[q]
            q += 1
            if op == 0x00:
                break
            if op == 0x01:
                si = blob[q] | (blob[q + 1] << 8)
                tid = blob[q + 2] | (blob[q + 3] << 8)
                q += 4
                if si >= meta["screens"]:
                    print("FLOW SCREEN BAD", prog, si)
                    fails += 1
                if tid != 0xFFFF and tid >= meta["n_texts"]:
                    print("FLOW TEXT BAD", prog, tid)
                    fails += 1
            elif op == 0x02:
                si = blob[q] | (blob[q + 1] << 8)
                ta = blob[q + 2] | (blob[q + 3] << 8)
                tb = blob[q + 4] | (blob[q + 5] << 8)
                q += 9
                if si >= meta["screens"] or ta >= meta["n_texts"] \
                        or tb >= meta["n_texts"]:
                    print("FLOW CHOICE BAD", prog, si, ta, tb)
                    fails += 1
            else:
                print("FLOW OPCODE BAD", prog, op)
                fails += 1
                break
        else:
            print("FLOW UNTERMINATED", prog)
            fails += 1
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
    # The runtime palette lives in src/engine.s; if it drifts from palette.json
    # (which the converters embed per tile) every tile shows the wrong colours.
    eng = open(os.path.join(ROOT, "src", "engine.s")).read()
    m = re.search(r"^palette:\s*\n\s*\.byte\s+([^\n]+)", eng, re.M)
    if not m:
        raise SystemExit("src/engine.s: palette table not found")
    eng_pal = [int(v.strip().lstrip("$"), 16) for v in re.split(r",", m.group(1).replace("$", "")) if v.strip()]
    if eng_pal != [int(v) for v in palette]:
        raise SystemExit("PALETTE DRIFT: src/engine.s %s != art/nes/palette.json %s"
                         % (eng_pal, [int(v) for v in palette]))

    code = assemble()
    story = build_story(screens, glyph_map)
    # inject the gallery overlay glyphs into the ROM's copy of CHR and record
    # their (bank, tile) positions so the engine can draw them in any window.
    chr_data, gal_table = inject_gallery_glyphs(chr_data, glyph_map)
    ngal = len(GAL_CHARS)
    gal_bytes = bytearray()
    gal_meta = {}
    for w in range(4):
        per_win = {}
        for j in range(ngal):
            b, t = gal_table[w * ngal + j]
            gal_bytes += bytes([b, t])
            per_win[GAL_CHARS[j]] = [b, t]
        gal_meta[str(w)] = per_win
    story["gallery_table"] = bytes(gal_bytes)
    story["n_screens"] = len(screens)
    names, blob, offsets, meta = build_blob(screens, palette, glyph_map, story)
    meta["gallery_glyphs"] = gal_meta
    json.dump({"screens": names,
               "texts": story["text_list"],
               "programs": story["programs"],
               "title_idx": story["title_idx"]},
              open(os.path.join(BUILD, "story_map.json"), "w"),
              ensure_ascii=False, indent=1)

    fails, worst = verify_blob(names, blob, offsets, screens, meta)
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
    print("  text/n_texts     = %d B / %d" % (meta["text_bytes"],
                                               meta["n_texts"]))
    print("  flow/programs    = %d B / %d" % (meta["flow_bytes"],
                                               meta["n_programs"]))
    print("  glyph_off/bytes  = %d / %d" % (meta["glyph_off"],
                                             meta["glyph_bytes"]))
    print("  prg_banks_used   = %d" % meta["prg_banks_used"])
    print("  title_idx        = %d" % meta["title_idx"])
    print("  first/last       = %s / %s"
          % (meta["first_screen"], meta["last_screen"]))
    print("STATUS: DONE")


if __name__ == "__main__":
    main()

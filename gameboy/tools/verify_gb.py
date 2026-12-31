#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Headless verification of the Game Boy ROM (PyBoy).

Checks every displayed byte against the data packed by build_gb.py:

  * title heroine picker (LEFT/RIGHT on all six heroines)
  * all 296 gallery images, including wraparound and +/-10 navigation
  * all six routes and six endings, including both choice cursor states
  * every dialogue/choice/ending frame, HUD frame and side/text frame
  * CPU auto-play from the title through route 0, its ending and back to
    title, plus "any key cancels auto" behaviour

All comparisons are exact 160x144 4-shade framebuffer comparisons.

Usage:
  python3 gameboy/tools/verify_gb.py
  python3 gameboy/tools/verify_gb.py --shots-dir verify/gb
"""
import argparse
import importlib.util
import json
import os
import struct
import sys
import time
import warnings

warnings.filterwarnings("ignore", message="Using SDL2 binaries")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pyboy import PyBoy  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
GBROOT = os.path.dirname(HERE)
ROOT = os.path.dirname(GBROOT)
DEFAULT_ROM = os.path.join(ROOT, "nesgalgam001.gb")
BLOBDIR = os.path.join(GBROOT, "build", "gen", "banks")


class Verifier:
    def __init__(self, rom, shots_dir=None):
        self.rom = rom
        self.shots_dir = shots_dir
        if shots_dir:
            os.makedirs(shots_dir, exist_ok=True)
        self.blob = self._load_blob()
        self._unpack_blob_offsets()
        self.tile_cache = {}
        self.screen_cache = {}
        self.failures = []
        self.checks = 0
        self.frames_checked = 0
        self.pyboy = None
        self.shots = []
        self.story = self._load_story()

    def _load_blob(self):
        data = bytearray()
        i = 0
        while True:
            path = os.path.join(BLOBDIR, "bank_%03d.bin" % i)
            if not os.path.exists(path):
                break
            with open(path, "rb") as fh:
                data += fh.read()
            i += 1
        if not data:
            raise SystemExit("data banks not found in %s; run build_gb.py first"
                             % BLOBDIR)
        return bytes(data)

    def _load_story(self):
        spec = importlib.util.spec_from_file_location(
            "nes_build", os.path.join(ROOT, "tools", "build.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        screens = json.load(open(os.path.join(ROOT, "art/nes/screens.json")))
        glyph = json.load(open(os.path.join(ROOT, "art/nes/glyph_map.json")))
        return mod.build_story(screens, glyph)

    def _u16(self, off):
        return struct.unpack_from("<H", self.blob, off)[0]

    def _u32(self, off):
        return struct.unpack_from("<I", self.blob, off)[0]

    def _unpack_blob_offsets(self):
        b = self.blob
        self.n_screens = self._u16(4)
        self.n_texts = self._u16(6)
        self.n_programs = b[8]
        self.screen_tab = self._u32(10)
        self.text_tab = self._u32(14)
        self.prog_tab = self._u32(18)
        self.hud_tab = self._u32(26)
        self.gal_tab = self._u32(30)
        self.hint_off = self._u32(34)
        self.blank_off = self._u32(46)
        ss = self._u32(38)
        st = self._u32(42)
        self.sel_screen = [self._u16(ss + 2 * i) for i in range(6)]
        self.sel_text = [self._u16(st + 2 * i) for i in range(6)]
        self.screen_names = list(json.load(open(
            os.path.join(ROOT, "art/nes/screens.json"))).keys())

    def screen_off(self, sid, mode):
        return self._u32(self.screen_tab + sid * 8 + (4 if mode else 0))

    def text_off(self, tid):
        return self._u32(self.text_tab + tid * 4)

    def hud_off(self, v):
        return self._u32(self.hud_tab + min(v, 99) * 4)

    def gal_off(self, idx):
        return self._u32(self.gal_tab + idx * 4)

    def decode_tile(self, tile):
        key = bytes(tile)
        out = self.tile_cache.get(key)
        if out is not None:
            return out
        out = np.zeros((8, 8), np.uint8)
        for y in range(8):
            lo = tile[y * 2]
            hi = tile[y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                out[y, x] = ((lo >> bit) & 1) | (((hi >> bit) & 1) << 1)
        self.tile_cache[key] = out
        return out

    def _frame_record(self, off, cells_n):
        nt = self._u16(off)
        cells = self.blob[off + 2:off + 2 + cells_n]
        tiles = self.blob[off + 2 + cells_n:off + 2 + cells_n + nt * 16]
        return nt, cells, tiles

    def compose_screen(self, sid, mode, top_off, bottom_off=None):
        key = (sid, mode, top_off, bottom_off)
        cached = self.screen_cache.get(key)
        if cached is not None:
            return cached
        off = self.screen_off(sid, mode)
        nt_s = self._u16(off)
        mapv = bytearray(self.blob[off + 2:off + 2 + 576])
        tiles = bytearray(self.blob[off + 2 + 576:
                                     off + 2 + 576 + nt_s * 16])
        nt_t, cells_t, tiles_t = self._frame_record(top_off, 40)
        for row in range(2):
            for col in range(20):
                mapv[row * 32 + col] = nt_s + cells_t[row * 20 + col]
        tiles += tiles_t
        base = nt_s + nt_t
        if bottom_off is not None:
            nt_b, cells_b, tiles_b = self._frame_record(bottom_off, 80)
            for row in range(4):
                for col in range(20):
                    mapv[(14 + row) * 32 + col] = base + cells_b[row * 20 + col]
            tiles += tiles_b
            base += nt_b
        assert base <= 256, ("tile overflow", sid, mode, base)
        out = np.zeros((144, 160), np.uint8)
        for ty in range(18):
            for tx in range(20):
                ti = mapv[ty * 32 + tx]
                out[ty * 8:(ty + 1) * 8, tx * 8:(tx + 1) * 8] = \
                    self.decode_tile(tiles[ti * 16:(ti + 1) * 16])
        self.screen_cache[key] = (out, base)
        return out, base

    def actual(self):
        rgb = np.asarray(self.pyboy.screen.ndarray)[:, :, :3]
        a = rgb[:, :, 0]
        return np.select([a == 255, a == 153, a == 85, a == 0],
                         [0, 1, 2, 3], default=255).astype(np.uint8)

    def save_shot(self, name):
        if not self.shots_dir:
            return
        rgb = np.asarray(self.pyboy.screen.ndarray)[:, :, :3]
        path = os.path.join(self.shots_dir, name + ".png")
        Image.fromarray(rgb).save(path)
        if name not in [s[0] for s in self.shots]:
            self.shots.append((name, rgb.copy()))

    def start(self):
        if self.pyboy is not None:
            self.pyboy.stop()
        self.pyboy = PyBoy(self.rom, window="null", sound_emulated=False)
        self.pyboy.set_emulation_speed(0)
        self.pyboy.tick(90, render=True)

    def tap(self, button, settle=9):
        self.pyboy.button_press(button)
        self.pyboy.tick(2, render=False)
        self.pyboy.button_release(button)
        self.pyboy.tick(settle, render=True)

    def check(self, name, sid, mode, top_off, bottom_off=None):
        exp, total = self.compose_screen(sid, mode, top_off, bottom_off)
        act = self.actual()
        self.checks += 1
        diff = int((exp != act).sum())
        if diff:
            ys, xs = np.where(exp != act)
            msg = ("FAIL %s: sid=%s mode=%s tiles=%d diff=%d bbox=(%d,%d,%d,%d)"
                   % (name, sid, mode, total, diff, ys.min(), ys.max(),
                      xs.min(), xs.max()))
            print(msg)
            self.failures.append(msg)
            return False
        self.frames_checked += 1
        return True

    def check_title(self, route, label=""):
        return self.check("title r%d%s" % (route, label),
                          self.sel_screen[route], 0, self.hint_off,
                          self.text_off(self.sel_text[route]))

    def check_gallery(self, idx):
        return self.check("gallery %d" % idx, idx, 1, self.gal_off(idx))

    def check_text(self, name, sid, tid, girl_aff):
        bot = (self.blank_off if tid == 0xFFFF else self.text_off(tid))
        return self.check(name, sid, 0, self.hud_off(girl_aff), bot)

    # ------------------------------------------------------------------
    def test_manual(self):
        self.start()
        # --- title navigation ---
        print("  title navigation (all 6 heroines)...")
        for r in range(6):
            if not self.check_title(r, " init"):
                return
            if r == 0:
                self.save_shot("title")
            self.tap("right")
        for r in (5, 4, 3, 2, 1, 0):
            self.tap("left")
            if not self.check_title(r, " left"):
                return

        # --- gallery: all 296 screens plus navigation rules ---
        print("  gallery (296 screens + wrap / +/-10)...")
        self.tap("b", settle=10)
        if not self.check_gallery(0):
            return
        for idx in range(1, self.n_screens):
            self.tap("right", settle=8)
            if not self.check_gallery(idx):
                return
            if idx in (3, 7):
                self.save_shot("gallery_%03d_%s"
                               % (idx, self.screen_names[idx]))
        self.tap("right")
        if not self.check_gallery(0):
            return
        self.tap("left")
        if not self.check_gallery(self.n_screens - 1):
            return
        self.tap("up")
        if not self.check_gallery(self.n_screens - 11):
            return
        self.tap("down")
        if not self.check_gallery(self.n_screens - 1):
            return
        self.tap("right")
        if not self.check_gallery(0):
            return
        self.tap("down")
        if not self.check_gallery(10):
            return
        self.tap("up")
        if not self.check_gallery(0):
            return
        self.tap("up")
        if not self.check_gallery(self.n_screens - 10):
            return
        self.tap("down")
        if not self.check_gallery(0):
            return
        for _ in range(6):
            self.tap("left", settle=7)
        if not self.check_gallery(self.n_screens - 6):
            return
        self.tap("down")
        if not self.check_gallery(4):
            return
        self.tap("a", settle=12)
        if not self.check_title(0, " after gallery"):
            return

        # --- six routes + six endings, both cursor states ---
        print("  six routes + endings (every frame, both choices)...")
        aff = [0] * 6
        for r in range(6):
            if not self.check_title(r, " route start"):
                return
            self.tap("a", settle=10)
            prog = self.story["programs"][r]
            cidx = 0
            for bi, beat in enumerate(prog["beats"]):
                op = beat["op"]
                if op == "end":
                    break
                if op == "text":
                    if not self.check_text("route %d beat %d" % (r, bi),
                                           beat["screen"], beat["text"],
                                           aff[r]):
                        return
                    if r == 0 and bi == 0:
                        self.save_shot("dialogue")
                    self.tap("a")
                elif op == "choice":
                    g = beat["whom"]
                    choose_second = ((r + cidx) % 2 == 1)
                    if not self.check_text(
                            "route %d choice %d sel" % (r, bi),
                            beat["screen"], beat["sel"], aff[g]):
                        return
                    if r == 0 and bi == 18:
                        self.save_shot("choice")
                    self.tap("down", settle=8)
                    if not self.check_text(
                            "route %d choice %d unsel" % (r, bi),
                            beat["screen"], beat["unsel"], aff[g]):
                        return
                    if choose_second:
                        self.tap("a")
                        aff[g] += beat["dB"]
                    else:
                        self.tap("down", settle=8)
                        if not self.check_text(
                                "route %d choice %d sel2" % (r, bi),
                                beat["screen"], beat["sel"], aff[g]):
                            return
                        self.tap("a")
                        aff[g] += beat["dA"]
                    cidx += 1
            eprog = self.story["programs"][6 + r]
            for bi, beat in enumerate(eprog["beats"]):
                if beat["op"] == "end":
                    break
                if not self.check_text("ending %d beat %d" % (r, bi),
                                       beat["screen"], beat["text"], aff[r]):
                    return
                if r == 0 and bi == 0:
                    self.save_shot("ending")
                self.tap("a")
            if not self.check_title((r + 1) % 6, " after ending %d" % r):
                return

    def test_auto(self):
        print("  CPU auto-play (title tour -> route 0 -> ending -> title)...")
        self.start()
        self.pyboy.button_press("select")
        self.pyboy.tick(2, render=False)
        self.pyboy.button_release("select")
        exp_map = {}

        def add(label, sid, mode, top, bot=None):
            arr, _ = self.compose_screen(sid, mode, top, bot)
            exp_map[bytes(arr.tobytes())] = label

        for r in range(6):
            add("title%d" % r, self.sel_screen[r], 0, self.hint_off,
                self.text_off(self.sel_text[r]))
        aff = [0] * 6
        expected = ["title0"] + ["title%d" % r for r in range(1, 6)]

        def add_program(prog, tag, girl):
            for bi, beat in enumerate(prog["beats"]):
                if beat["op"] == "end":
                    break
                if beat["op"] == "text":
                    label = "%s.b%d" % (tag, bi)
                    add(label, beat["screen"], 0, self.hud_off(aff[girl]),
                        self.blank_off if beat["text"] == 0xFFFF else
                        self.text_off(beat["text"]))
                    expected.append(label)
                elif beat["op"] == "choice":
                    g = beat["whom"]
                    label = "%s.b%d.sel" % (tag, bi)
                    add(label, beat["screen"], 0, self.hud_off(aff[g]),
                        self.text_off(beat["sel"]))
                    expected.append(label)
                    aff[g] += beat["dA"]

        add_program(self.story["programs"][0], "r0", 0)
        add_program(self.story["programs"][6], "end0", 0)
        expected.append("title1")

        actual_seq = [exp_map.get(bytes(self.actual().tobytes()))]
        last = actual_seq[0]
        frames = 0
        t0 = time.time()
        while frames < 12000:
            self.pyboy.tick(1, render=True)
            frames += 1
            lab = exp_map.get(bytes(self.actual().tobytes()))
            if lab is not None and lab != last:
                actual_seq.append(lab)
                last = lab
                if len(actual_seq) >= len(expected) and lab == "title1":
                    if actual_seq == expected:
                        break
        if actual_seq != expected:
            msg = ("FAIL auto sequence: got %d states, expected %d; first diff %s"
                   % (len(actual_seq), len(expected),
                      next((("%d:%s!=%s" % (i, a, b))
                            for i, (a, b) in enumerate(zip(actual_seq, expected))
                            if a != b), "length")))
            print(msg)
            self.failures.append(msg)
        else:
            self.frames_checked += len(expected)
            self.checks += len(expected)
            print("    auto sequence OK (%d states, %d frames, %.1fs)"
                  % (len(expected), frames, time.time() - t0))

        # Any non-SELECT input cancels auto.  Test on a fresh title screen.
        self.start()
        self.pyboy.button_press("select")
        self.pyboy.tick(2, render=False)
        self.pyboy.button_release("select")
        self.pyboy.tick(1, render=True)
        if not self.check_title(0, " auto toggle"):
            return
        self.tap("left", settle=8)
        if not self.check_title(5, " cancel auto"):
            return
        self.pyboy.tick(300, render=True)
        if not self.check_title(5, " stays cancelled"):
            return

    def make_contact_sheet(self):
        if not self.shots_dir or not self.shots:
            return
        scale = 3
        cols = 2
        tiles = []
        for name, rgb in self.shots:
            im = Image.fromarray(rgb).resize(
                (160 * scale, 144 * scale), Image.NEAREST)
            tiles.append((name, im))
        w = 160 * scale
        h = 144 * scale
        label_h = 20
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (w + 12) + 12,
                                  rows * (h + label_h + 12) + 12),
                          (32, 32, 32))
        draw = ImageDraw.Draw(sheet)
        for i, (name, im) in enumerate(tiles):
            cx = 12 + (i % cols) * (w + 12)
            cy = 12 + (i // cols) * (h + label_h + 12)
            draw.text((cx + 2, cy + 2), name, fill=(255, 255, 255))
            sheet.paste(im, (cx, cy + label_h))
        sheet.save(os.path.join(self.shots_dir, "contact_sheet.png"))

    def run(self):
        print("ROM: %s (%d bytes)" % (self.rom, os.path.getsize(self.rom)))
        t0 = time.time()
        self.test_manual()
        self.test_auto()
        self.make_contact_sheet()
        self.pyboy.stop()
        summary = {
            "rom": self.rom,
            "rom_bytes": os.path.getsize(self.rom),
            "screens": self.n_screens,
            "texts": self.n_texts,
            "programs": self.n_programs,
            "pixel_comparisons": self.checks,
            "displayed_frames_exact": self.frames_checked,
            "failures": self.failures,
            "elapsed_seconds": round(time.time() - t0, 2),
            "shots": [name for name, _ in self.shots],
        }
        if self.shots_dir:
            with open(os.path.join(self.shots_dir, "verify_summary.json"),
                      "w") as fh:
                json.dump(summary, fh, indent=1)
        print("checks=%d exact_frames=%d failures=%d time=%.1fs"
              % (self.checks, self.frames_checked, len(self.failures),
                 summary["elapsed_seconds"]))
        if self.failures:
            raise SystemExit(1)
        print("ALL GAME BOY CHECKS PASSED")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", default=DEFAULT_ROM)
    ap.add_argument("--shots-dir", default=None)
    args = ap.parse_args()
    Verifier(args.rom, args.shots_dir).run()


if __name__ == "__main__":
    main()

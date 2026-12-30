#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""convert_faces.py -- convert every composed scene with the face-fix pipeline.

Replaces tools/reconvert_all.py.  For each art/scenes/<name>.png:

  1. line-first region repaint  (tools/linefirst.py)   -> crisp lines, flat fills
  2. nesimg.convert(..., dither=False)                -> flat face (no dither)
  3. write  art/nes/<name>.npz, <name>_prev.png, <name>_4x.png
  4. record metrics: line_survival, face_flat_noise, unique_tiles, banks, de00

PALETTE STRATEGY (--palette):
  shared   (default) ONE auto palette fitted to all scenes and shared by every
           screen, so tiles stay shareable across screens and CHR fits 1 MiB.
  per-scene  a palette fitted to each scene individually (nesimg.convert
           palette=None).  Best colours, but the global CHR union explodes
           (measured 274 banks > 256) and does NOT fit MMC5's 1 MiB CHR.
  group    a palette fitted per character / CG group.

usage:
  /usr/bin/python3 tools/convert_faces.py [--palette shared|per-scene|group]
                                          [--jobs N] [--limit N]
Does NOT touch src/ or run tools/pack_chr.py / tools/build.py.
"""
import argparse
import glob
import importlib.util
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
W, H = 256, 240

_MODS = {}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def mods():
    if not _MODS:
        _MODS["nesimg"] = _load("nesimg", os.path.join(HERE, "nesimg.py"))
        _MODS["linefirst"] = _load("linefirst", os.path.join(HERE, "linefirst.py"))
    return _MODS


def group_of(name):
    parts = name.split("__")
    if len(parts) > 1 and name.startswith(("cg__",)):
        return "cg"
    return parts[1].split("_")[0] if len(parts) > 1 else "cg"


def repaint_one(path):
    linefirst = mods()["linefirst"]
    name = os.path.splitext(os.path.basename(path))[0]
    src = Image.open(path).convert("RGB")
    rep, line_mask, fbox = linefirst.scene_linefirst(src)
    return name, np.asarray(rep, np.uint8), np.asarray(src, np.uint8), line_mask, fbox


def convert_one(job):
    """job = (name, src_arr, src_scene_arr, line_mask, fbox, palette)."""
    name, rep_arr, scene_arr, line_mask, fbox, palette = job
    m = mods()
    nesimg = m["nesimg"]
    rep = Image.fromarray(rep_arr, "RGB")
    res = nesimg.convert(rep, palette=(list(palette) if palette is not None else None),
                         dither=False)
    tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    rec = nesimg.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])

    mt = dict(res["metrics"])
    # line survival: fraction of the ORIGINAL scene's lines still dark in output
    src_lines = m["linefirst"].line_mask_raw(scene_arr, delta=20, win=7, edge_thr=60)
    rl = rec @ nesimg.LUMA
    mt["line_survival"] = float((rl < 60)[src_lines].mean()) if src_lines.any() else 1.0
    # face flat noise: high-frequency energy on the flat skin area of the face box
    if fbox is None:
        mt["face_flat_noise"] = 0.0
    else:
        x0, y0, x1, y1 = fbox
        reg = np.zeros((H, W), bool); reg[y0:y1, x0:x1] = True
        lum = rep_arr @ nesimg.LUMA
        pad = np.pad(lum, 2, mode="edge"); win5 = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
        var = np.clip((win5 ** 2).mean(axis=(-1, -2)) - win5.mean(axis=(-1, -2)) ** 2, 0, None)
        floor = np.percentile(var[reg], 20.0) if reg.any() else 0.0
        flat = reg & (var <= max(floor, 4.0)) if reg.any() else reg
        if flat.sum() < 20:
            flat = reg
        ol = rec @ nesimg.LUMA
        opad = np.pad(ol, 2, mode="edge"); owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
        mt["face_flat_noise"] = float((ol - owin.mean(axis=(-1, -2)))[flat].std()) if flat.any() else 0.0
    mt["face_box"] = list(fbox) if fbox else None
    mt["line_px"] = int(line_mask.sum())
    # store the converter INPUT (the repainted image) as src so verify_img can
    # reproduce metrics.de00_* exactly.
    return name, tiles, res, mt, rep_arr


def save_one(result, outdir):
    name, tiles, res, mt, src_a = result
    np.savez(os.path.join(outdir, name + ".npz"),
             tiles=tiles,
             nt=res["nt"].astype(np.uint16),
             pos_pal=np.frombuffer(res["pos_pal"], np.uint8),
             palette=np.array(res["palette"], np.uint8),
             metrics=json.dumps(mt),
             src=src_a)
    m = mods()["nesimg"]
    rec = m.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])
    prev = Image.fromarray(rec, "RGB")
    prev.save(os.path.join(outdir, name + "_prev.png"))
    prev.resize((W * 4, H * 4), Image.NEAREST).save(
        os.path.join(outdir, name + "_4x.png"))
    return name, mt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default=os.path.join(ROOT, "art/scenes"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "art/nes"))
    ap.add_argument("--palette", choices=["shared", "per-scene", "group"], default="shared")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.scenes, "*.png")))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("ERROR: no scenes in", args.scenes, file=sys.stderr)
        return 1
    os.makedirs(args.outdir, exist_ok=True)
    m = mods()
    nesimg = m["nesimg"]

    t = time.time()
    # pass 1: line-first repaint every scene once
    reps = {}
    with ProcessPoolExecutor(args.jobs) as ex:
        for name, rep, src, lmask, fbox in ex.map(repaint_one, files):
            reps[name] = (rep, src, lmask, fbox)
    print("repainted %d scenes in %.1fs" % (len(reps), time.time() - t), flush=True)

    # palette per scene
    palmap = {}
    if args.palette == "per-scene":
        palmap = {n: None for n in reps}
    elif args.palette == "group":
        groups = defaultdict(list)
        for n in reps:
            groups[group_of(n)].append(n)
        for g, members in groups.items():
            srcs = [reps[n][0] for n in members]
            pal = nesimg.global_palette(srcs)
            for n in members:
                palmap[n] = pal
        print("group palettes:", len(groups), flush=True)
    else:  # shared
        srcs = [reps[n][0] for n in reps]
        gp = nesimg.global_palette(srcs)
        print("shared palette =", [hex(c) for c in gp], flush=True)
        palmap = {n: gp for n in reps}

    # pass 2: convert
    jobs = [(n, reps[n][0], reps[n][1], reps[n][2], reps[n][3], palmap[n]) for n in reps]
    rows = {}
    with ProcessPoolExecutor(args.jobs) as ex:
        for res in ex.map(convert_one, jobs):
            name, mt = save_one(res, args.outdir)
            rows[name] = mt
    print("converted %d in %.1fs" % (len(rows), time.time() - t), flush=True)

    total_tiles = sum(mt["unique_tiles"] for mt in rows.values())
    mx = max(rows.items(), key=lambda kv: kv[1]["unique_tiles"])
    surv = float(np.mean([mt["line_survival"] for mt in rows.values()]))
    ffn = float(np.mean([mt["face_flat_noise"] for mt in rows.values()]))
    de = float(np.mean([mt["de00_mean"] for mt in rows.values()]))

    json.dump(rows, open(os.path.join(args.outdir, "convert_metrics.json"), "w"),
              ensure_ascii=False)
    report = [
        "# convert_faces report (line-first repaint, dither off, palette=%s)" % args.palette,
        "",
        "screens               = %d" % len(rows),
        "sum unique tiles      = %d" % total_tiles,
        "max unique per screen = %d (%s)" % (mx[1]["unique_tiles"], mx[0]),
        "mean line_survival    = %.3f" % surv,
        "mean face_flat_noise  = %.3f" % ffn,
        "mean de00_mean        = %.3f" % de,
        "elapsed               = %.1fs" % (time.time() - t),
    ]
    open(os.path.join(args.outdir, "convert_report.md"), "w").write("\n".join(report) + "\n")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())

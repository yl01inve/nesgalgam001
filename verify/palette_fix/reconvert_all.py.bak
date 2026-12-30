#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reconvert_all.py -- re-convert every composed scene with the fixed global
palette (which now always contains a vivid blue via nesimg._ensure_blue).

usage:
  /usr/bin/python3 tools/reconvert_all.py [--scenes art/scenes] [--outdir art/nes]
                                          [--palette auto|path/to/palette.json]
                                          [--limit N]

Writes art/nes/<name>.npz, <name>_prev.png, <name>_4x.png and
art/nes/global_palette.json, then prints a metrics summary.

It does NOT touch src/ or run tools/build.py / tools/pack_chr.py.
"""
import argparse
import glob
import importlib.util
import json
import os
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load_nesimg():
    spec = importlib.util.spec_from_file_location("nesimg", os.path.join(HERE, "nesimg.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default=os.path.join(ROOT, "art/scenes"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "art/nes"))
    ap.add_argument("--palette", default="auto")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    m = load_nesimg()
    files = sorted(glob.glob(os.path.join(args.scenes, "*.png")))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("ERROR: no scenes in", args.scenes, file=sys.stderr)
        return 1
    os.makedirs(args.outdir, exist_ok=True)

    if args.palette == "auto":
        srcs = [np.asarray(Image.open(f).convert("RGB")) for f in files]
        t = time.time()
        palette = m.global_palette(srcs)
        print("computed global_palette in %.1fs" % (time.time() - t))
    else:
        palette = [int(c) for c in json.load(open(args.palette))]
    print("palette =", palette)
    has_blue = any(m._is_blue(c) for c in palette)
    print("has vivid blue:", has_blue)

    total_tiles = 0
    mx = 0
    worst = None
    t = time.time()
    for i, f in enumerate(files):
        name = os.path.splitext(os.path.basename(f))[0]
        img = Image.open(f).convert("RGB")
        res = m.convert(img, palette=palette)
        mt = res["metrics"]
        tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8).reshape(-1, 16)
        np.savez(
            os.path.join(args.outdir, name + ".npz"),
            tiles=tiles,
            nt=res["nt"].astype(np.uint16),
            pos_pal=np.frombuffer(res["pos_pal"], np.uint8),
            palette=np.array(res["palette"], np.uint8),
            metrics=json.dumps(mt),
            src=np.asarray(img, np.uint8),
        )
        rec = m.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])
        prev = Image.fromarray(rec, "RGB")
        prev.save(os.path.join(args.outdir, name + "_prev.png"))
        prev.resize((m.W * 4, m.H * 4), Image.NEAREST).save(
            os.path.join(args.outdir, name + "_4x.png"))
        total_tiles += mt["unique_tiles"]
        if mt["unique_tiles"] > mx:
            mx = mt["unique_tiles"]
            worst = name
        if (i + 1) % 50 == 0:
            print("  ...%d/%d" % (i + 1, len(files)))

    with open(os.path.join(args.outdir, "global_palette.json"), "w") as fh:
        json.dump(palette, fh)
    print("wrote %d npz to %s in %.1fs" % (len(files), args.outdir, time.time() - t))
    print("sum unique tiles = %d ; max per screen = %d (%s)" % (total_tiles, mx, worst))
    return 0


if __name__ == "__main__":
    sys.exit(main())

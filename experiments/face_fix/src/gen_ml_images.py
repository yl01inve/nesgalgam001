#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_ml_images.py -- build model-friendly comparison images.

 - rankstrip: src + all methods as fixed 256x256 NEAREST tiles (labelled).
 - pairs:     two 256x256 tiles LEFT/RIGHT (unlabelled) for pairwise forced
              choice; order alternated to control position bias.

Reads metrics.json for the per-image face bbox and regen face tiles from the
1x _prev.png outputs (so tiles reflect exactly what the experiment produced).
"""
import json
import os
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
OUT = os.path.join(FFX, "out")
IN = os.path.join(FFX, "in")
CMP = os.path.join(FFX, "cmp")
PAIR = os.path.join(CMP, "pairs")
TILE = 256

TAGS = ["A_baseline", "B_bayer12", "C_facemask_nodither", "D_nodither",
        "E_facefirst_palette", "F_edgeboost"]
PAIR_SET = ["A_baseline", "B_bayer12", "C_facemask_nodither", "D_nodither",
            "E_facefirst_palette"]


def face_tile(kind, path, bx):
    im = Image.open(path).convert("RGB").crop((bx[0], bx[1], bx[2], bx[3]))
    return im.resize((TILE, TILE), Image.NEAREST)


def main():
    os.makedirs(PAIR, exist_ok=True)
    rows = json.load(open(os.path.join(FFX, "metrics.json")))
    bx_by_img = {}
    for r in rows:
        bx_by_img[r["image"]] = r["bx"]
    manifest = {"rankstrips": {}, "pairs": {}}
    for name, bx in bx_by_img.items():
        # rank strip
        tiles = [("src(orig)", face_tile("src", os.path.join(IN, name + ".png"), bx))]
        for t in TAGS:
            tiles.append((t, face_tile("out", os.path.join(OUT, f"{name}__{t}_prev.png"), bx)))
        lbl = 24
        M = Image.new("RGB", (TILE * len(tiles), TILE + lbl), (15, 15, 15))
        d = ImageDraw.Draw(M)
        for i, (t, im) in enumerate(tiles):
            M.paste(im, (i * TILE, lbl))
            d.text((i * TILE + 4, 6), t, fill=(255, 255, 0))
        M.save(os.path.join(CMP, f"{name}__rankstrip.png"))
        manifest["rankstrips"][name] = os.path.join(CMP, f"{name}__rankstrip.png")

        # pairwise
        for i in range(len(PAIR_SET)):
            for j in range(i + 1, len(PAIR_SET)):
                a, b = PAIR_SET[i], PAIR_SET[j]
                ta = face_tile("out", os.path.join(OUT, f"{name}__{a}_prev.png"), bx)
                tb = face_tile("out", os.path.join(OUT, f"{name}__{b}_prev.png"), bx)
                # even (i+j) -> A left, odd -> A right (position balance)
                if (i + j) % 2 == 0:
                    left, right = ta, tb; lm, rm = a, b
                else:
                    left, right = tb, ta; lm, rm = b, a
                P = Image.new("RGB", (TILE * 2 + 8, TILE + 24), (15, 15, 15))
                P.paste(left, (0, 24)); P.paste(right, (TILE + 8, 24))
                d = ImageDraw.Draw(P)
                d.text((6, 6), "LEFT", fill=(255, 255, 0))
                d.text((TILE + 14, 6), "RIGHT", fill=(255, 255, 0))
                fn = f"{name}__{a}_vs_{b}.png"
                P.save(os.path.join(PAIR, fn))
                manifest["pairs"][f"{name}__{a}_vs_{b}"] = {
                    "path": os.path.join(PAIR, fn), "left": lm, "right": rm,
                    "pair": [a, b]}
    json.dump(manifest, open(os.path.join(CMP, "ml_manifest.json"), "w"),
              ensure_ascii=False, indent=2)
    print("rankstrips", len(manifest["rankstrips"]), "pairs", len(manifest["pairs"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

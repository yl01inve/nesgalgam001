#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_experiment.py -- 立繪臉部清晰度：同一批舊原圖 x 不同 NES 轉檔手法。

All methods convert the SAME 256x240 inputs (contain-fit from art/raw) with the
SAME fixed global NES palette, so differences come only from the conversion
technique.  No image regeneration.

Methods (tags):
  A baseline            k=18 div=6 dither (current ROM pipeline)
  B bayer12             adaptive Bayer k=12 t0=3 t1=8
  C facemask_nodither   face/skin region amplitude -> 0, background k=18 d6
  D nodither            dither disabled everywhere
  E facemask_bayer12    face/skin amplitude -> 0 + background k=12 t0=3 t1=8
  F facefirst_palette   palette fitted with face pixels up-weighted, face nodither
  G edgeboost           unsharp on face region + face nodither

Outputs (under experiments/face_fix/):  out/, faces/, metrics.json, masks/
"""
import importlib.util
import json
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
sys.path.insert(0, HERE)

spec = importlib.util.spec_from_file_location("nesimg", os.path.join(HERE, "nesimg.py"))
nesimg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nesimg)
import facemask  # noqa: E402

W, H = 256, 240
BACKDROP = 0x0F
GP = [15, 32, 33, 16, 15, 0, 7, 22, 15, 54, 55, 16, 15, 48, 16, 12]  # art/nes/global_palette.json


def rec_from(res):
    tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    return nesimg.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])


def lab(a):
    return nesimg.rgb_to_lab(a.astype(np.float64))


def face_crop_box(bbox):
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = max(128, (x1 - x0) + 16, (y1 - y0) + 16)
    side = min(side, W, H)
    bx0 = int(max(0, min(W - side, cx - side / 2)))
    by0 = int(max(0, min(H - side, cy - side / 2)))
    return bx0, by0, bx0 + side, by0 + side


def face_flat_noise(src, rec, facemask_bool):
    """high-freq energy in flat skin regions inside the face (dither noise)."""
    lum = src @ nesimg.LUMA
    pad = np.pad(lum, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
    var = np.clip((win ** 2).mean(axis=(-1, -2)) - win.mean(axis=(-1, -2)) ** 2, 0, None)
    floor = np.percentile(var[facemask_bool], 20.0) if facemask_bool.any() else 0.0
    flat = facemask_bool & (var <= max(floor, 4.0))
    if flat.sum() < 20:
        flat = facemask_bool
    ol = rec @ nesimg.LUMA
    opad = np.pad(ol, 2, mode="edge")
    owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
    res = ol - owin.mean(axis=(-1, -2))
    return float(res[flat].std())


def build_face_palette(src, m):
    """face-first palette: pool = image + 4x the face-region pixels."""
    face = src[m > 0.5]
    if len(face) < 200:
        face = src.reshape(-1, 3)
    pool = [src] + [face.reshape(1, -1, 3)] * 4
    return nesimg.global_palette(pool)


def edge_boost(src, m):
    im = Image.fromarray(src.astype(np.uint8))
    blur = np.asarray(im.filter(ImageFilter.GaussianBlur(1.2)), np.float64)
    boost = np.clip(src.astype(np.float64) + 0.8 * (src.astype(np.float64) - blur), 0, 255)
    out = src.astype(np.float64).copy()
    mm = (m > 0.25)[..., None]
    out = np.where(mm, boost, out)
    return out


def methods_for(src, m):
    """Return list of (tag, kwargs, palette). kwargs for nesimg.convert."""
    fp = build_face_palette(src, m)
    eb = edge_boost(src, m).astype(np.uint8)
    return [
        ("A_baseline", dict(palette=GP), src),
        ("B_bayer12", dict(palette=GP, dither_k=12, dither_t0=3, dither_t1=8), src),
        ("C_facemask_nodither", dict(palette=GP, mask=m), src),
        ("D_nodither", dict(palette=GP, dither=False), src),
        ("E_facefirst_palette", dict(palette=fp, mask=m), src),
        ("F_edgeboost", dict(palette=GP, mask=m), eb),
    ]


def main(argv):
    in_dir = argv[1] if len(argv) > 1 else os.path.join(FFX, "in")
    names = argv[2:] or [os.path.splitext(f)[0] for f in sorted(os.listdir(in_dir))
                         if f.endswith(".png")]
    out_dir = os.path.join(FFX, "out"); os.makedirs(out_dir, exist_ok=True)
    face_dir = os.path.join(FFX, "faces"); os.makedirs(face_dir, exist_ok=True)
    mask_dir = os.path.join(FFX, "masks"); os.makedirs(mask_dir, exist_ok=True)

    allm = []
    for name in names:
        src = np.asarray(Image.open(os.path.join(in_dir, name + ".png")).convert("RGB"))
        m, bb = facemask.face_mask(src)
        bx = face_crop_box(bb)
        fsrc = src[bx[1]:bx[3], bx[0]:bx[2]]
        Image.fromarray(fsrc).resize((fsrc.shape[1] * 4, fsrc.shape[0] * 4), Image.NEAREST)\
            .save(os.path.join(face_dir, f"{name}__src_face_4x.png"))
        # mask visualisation
        vis = src.copy(); vis[m > 0] = (0.5 * vis[m > 0] + 0.5 * np.array([255, 0, 255])).astype(np.uint8)
        Image.fromarray(vis).resize((W * 2, H * 2), Image.NEAREST).save(
            os.path.join(mask_dir, name + "_mask.png"))
        fmb = m.astype(bool)[bx[1]:bx[3], bx[0]:bx[2]]
        mask_full = m.astype(bool)

        for tag, kw, img_array in methods_for(src, m):
            im = Image.fromarray(img_array.astype(np.uint8), "RGB")
            res = nesimg.convert(im, **kw)
            rec = rec_from(res)
            mt = res["metrics"]
            # per-method outputs
            Image.fromarray(rec).save(os.path.join(out_dir, f"{name}__{tag}_prev.png"))
            Image.fromarray(rec).resize((W * 4, H * 4), Image.NEAREST).save(
                os.path.join(out_dir, f"{name}__{tag}_4x.png"))
            frec = rec[bx[1]:bx[3], bx[0]:bx[2]]
            Image.fromarray(frec).resize((frec.shape[1] * 4, frec.shape[0] * 4), Image.NEAREST).save(
                os.path.join(face_dir, f"{name}__{tag}_face_4x.png"))
            # metrics
            de = nesimg.ciede2000(lab(fsrc), lab(frec)).ravel()
            fde = float(de.mean()); fde95 = float(np.percentile(de, 95))
            ffn = face_flat_noise(src, rec, mask_full)
            row = dict(image=name, tag=tag, bx=list(bx),
                       face_de00_mean=fde, face_de00_p95=fde95, face_flat_noise=ffn,
                       global_de00_mean=mt["de00_mean"], global_de00_p95=mt["de00_p95"],
                       global_flat_noise=mt["flat_noise"], unique_tiles=mt["unique_tiles"],
                       banks=mt["banks"], overflow=mt["overflow"], face_mask_frac=float(m.mean()))
            allm.append(row)
            print(f"{name:20s} {tag:22s} face_de00={fde:6.3f} face_flat={ffn:6.3f} "
                  f"glob_de00={mt['de00_mean']:6.3f} glob_flat={mt['flat_noise']:6.3f} "
                  f"tiles={mt['unique_tiles']:3d} banks={mt['banks']}", flush=True)

    with open(os.path.join(FFX, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(allm, f, ensure_ascii=False, indent=2)
    print("\nwrote metrics.json  rows=%d" % len(allm))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

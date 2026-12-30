#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""linefirst.py -- G5: 線稿優先 + 區域重塗 reconstruction (line-art-first + region repaint).

Reconstruction pipeline (user-specified), replacing blind downsample+quantise:

  (1) 線稿層 : dark lines from the OLD source via a local adaptive threshold
      (gray < local-median - delta) unioned with colour-boundary edges;
      downsampled with MAX-pooling (a target cell covering any line px becomes
      a line); then thinned to ~1px.
  (2) 色塊層 : median-filter the source to flatten gradients, area-downsample,
      map to nearest NES colour.  Flat regions get NO dither / no diffusion.
  (3) 合成   : line px -> black; else -> region colour.
  (4) attribute: quantise the composite with the shared palette via per-8x8-tile
      palette selection, dither=False (face tiles never dithered).

No generation -- only crop / median / threshold / palette / dither.
Supports both full-image contain-fit (`tight=False`) and the tight head crop
(`tight=True`, top 0.62 of the source) so line-first can also be combined with
the head crop.
"""
import importlib.util
import os

import numpy as np
from PIL import Image, ImageFilter

W, H = 256, 240
LUMA = np.array([0.299, 0.587, 0.114])
_HERE = os.path.dirname(os.path.abspath(__file__))


def _nesimg():
    spec = importlib.util.spec_from_file_location("nesimg", os.path.join(_HERE, "nesimg.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def line_mask_raw(rgb, delta=16, win=9, edge_thr=55):
    rgb = rgb.astype(np.float64)
    g = rgb @ LUMA
    gi = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8), "L")
    med = np.asarray(gi.filter(ImageFilter.MedianFilter(win)), np.float64)
    line = g < (med - delta)
    de = np.zeros_like(line)
    de[:, 1:] |= np.abs(np.diff(rgb, axis=1)).sum(-1) > edge_thr
    de[1:, :] |= np.abs(np.diff(rgb, axis=0)).sum(-1) > edge_thr
    return line | de


def _thin(mask):
    m = mask.copy()
    up = np.roll(m, 1, 0); dn = np.roll(m, -1, 0)
    lf = np.roll(m, 1, 1); rt = np.roll(m, -1, 1)
    return m & ~((lf & rt) & (up & dn))


def _src_crop(raw, tight, crop_frac):
    w, h = raw.size
    if not tight:
        return raw, (0, 0, w, h)
    ch = int(round(crop_frac * h))
    cw = min(w, int(round(ch * (W / H))))
    cx = (w - cw) // 2
    return raw.crop((cx, 0, cx + cw, ch)), (cx, 0, cx + cw, ch)


def _lines_to_frame(lin, crop_wh, tight):
    cw, ch = crop_wh
    if not tight and abs(min(W / cw, H / ch) - 0.5) < 1e-6:   # 384x480 -> 192x240
        return np.asarray(Image.fromarray((lin * 255).astype(np.uint8), "L")
                          .resize((cw // 2, ch // 2), Image.BOX)) > 0, (W - cw // 2) // 2, 0, cw // 2, ch // 2
    small = np.asarray(Image.fromarray((lin * 255).astype(np.uint8), "L")
                       .resize((W if tight else int(round(cw * min(W / cw, H / ch))),
                                H if tight else int(round(ch * min(W / cw, H / ch)))), Image.BOX)) > 0
    nw, nh = small.shape[1], small.shape[0]
    return small, (W - nw) // 2, (H - nh) // 2, nw, nh


def line_first(raw_path, palette, *, tight=False, crop_frac=0.62, delta=16, win=9,
               edge_thr=55, med_size=5, fill=(0, 0, 0)):
    nesimg = _nesimg()
    raw = Image.open(raw_path).convert("RGB")
    crop, _ = _src_crop(raw, tight, crop_frac)

    lin = line_mask_raw(np.asarray(crop, np.uint8), delta, win, edge_thr)
    small, ox, oy, nw, nh = _lines_to_frame(lin, crop.size, tight)
    lines256 = np.zeros((H, W), bool)
    lines256[oy:oy + nh, ox:ox + nw] = small
    lines256 = _thin(lines256)

    flat = crop.filter(ImageFilter.MedianFilter(med_size))
    color = flat.resize((nw, nh), Image.BOX)
    canvas = Image.new("RGB", (W, H), raw.getpixel((0, 0)))
    canvas.paste(color, (ox, oy))
    color_arr = np.asarray(canvas, np.uint8).astype(np.float64)

    comp = color_arr.copy()
    comp[lines256] = np.array(fill, np.float64)
    comp_img = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), "RGB")

    res = nesimg.convert(comp_img, palette=palette, dither=False)
    tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    rec = nesimg.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])
    return Image.fromarray(rec, "RGB"), lines256, {"line_px": int(lines256.sum())}

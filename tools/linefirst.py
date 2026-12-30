#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""linefirst.py -- 線稿優先重塗 (line-art-first region repaint) for nesgalgam001.

Ported / refined from refgal `experiments/face_fix2/src/linefirst.py` (G5c route),
applied to a full 256x240 composed scene instead of a single full-screen portrait.

Pipeline (per user-specified theory of the correct fix):
  (a) 抽暗線 : dark lines via a LOCAL adaptive threshold (gray < local-median -
      delta) UNIONED with colour-boundary edges; the line layer is downsampled
      with MAX-pooling (a target cell touching any line px becomes a line), then
      thinned to ~1px.
  (b) 色塊層 : median-filter the source to flatten gradients, area-downsample,
      map to the nearest NES colour (done later inside nesimg.convert with
      dither=False -> flat regions get NO dither / no diffusion).
  (c) 合成   : line px -> fill colour (black); otherwise -> region colour.
  (d) 臉部框 : detect the skin/face box; inside it do NOT diffuse and apply an
      extra flat pass so the face is a flat colour field (no dither noise).

Output: 256x240 RGB PIL image ready for nesimg.convert(palette=None, dither=False).

No generation of any kind -- crop / median / threshold / thin only.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

W, H = 256, 240
LUMA = np.array([0.299, 0.587, 0.114])


# --------------------------------------------------------------------------- #
# line extraction
# --------------------------------------------------------------------------- #
def line_mask_raw(rgb, delta=16, win=9, edge_thr=55):
    """Dark lines (local adaptive threshold) unioned with colour edges."""
    rgb = np.asarray(rgb, np.float64)
    g = rgb @ LUMA
    gi = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8), "L")
    med = np.asarray(gi.filter(ImageFilter.MedianFilter(win)), np.float64)
    line = g < (med - delta)
    de = np.zeros_like(line)
    de[:, 1:] |= np.abs(np.diff(rgb, axis=1)).sum(-1) > edge_thr
    de[1:, :] |= np.abs(np.diff(rgb, axis=0)).sum(-1) > edge_thr
    return line | de


def _thin(mask):
    """Crude 1px thinning: drop pixels whose 4-neighbourhood is all set."""
    m = mask.copy()
    up = np.roll(m, 1, 0); dn = np.roll(m, -1, 0)
    lf = np.roll(m, 1, 1); rt = np.roll(m, -1, 1)
    return m & ~((lf & rt) & (up & dn))


def maxpool_bool(mask, fy, fx):
    """MAX-pool a boolean mask by integer factors (any set -> set)."""
    if fy == 1 and fx == 1:
        return mask
    h, w = mask.shape
    Hh, Ww = (h // fy) * fy, (w // fx) * fx
    m = mask[:Hh, :Ww].reshape(Hh // fy, fy, Ww // fx, fx)
    return m.any(axis=(1, 3))


# --------------------------------------------------------------------------- #
# face / skin detection (ported from experiments/face_fix2)
# --------------------------------------------------------------------------- #
def strict_skin(im):
    r, g, b = (im[..., i].astype(np.float64) for i in range(3))
    mn = im.min(-1).astype(np.float64); mx = im.max(-1).astype(np.float64)
    return (r > 150) & (g > 110) & (b > 90) & (mn > 95) & (r > g) & (g >= b) \
        & ((r - b) > 12) & ((r - b) < 95) & ((mx - mn) < 80) & ((r - g) >= (g - b))


def face_box_of(im, max_hfrac=0.60):
    """Return (x0, y0, x1, y1) face box from skin pixels, or None."""
    sk = strict_skin(np.asarray(im, np.uint8))
    if sk.sum() < 200:
        return None
    rc = sk.sum(1); cc = sk.sum(0)
    ys = np.where(rc >= 0.30 * rc.max())[0]
    xs = np.where(cc >= 0.30 * cc.max())[0]
    if len(ys) == 0 or len(xs) == 0:
        return None
    y0 = int(ys.min()); y1 = int(min(ys.max(), y0 + int(max_hfrac * H)))
    x0 = int(xs.min()); x1 = int(xs.max())
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    # small pad so eyes / brows (not skin coloured) are inside
    px = int(0.06 * (x1 - x0)) + 2
    py = int(0.06 * (y1 - y0)) + 2
    return (max(0, x0 - px), max(0, y0 - py), min(W, x1 + px), min(H, y1 + py))


# --------------------------------------------------------------------------- #
# main entry
# --------------------------------------------------------------------------- #
def scene_linefirst(img, *, tight_head=False, crop_frac=0.62, delta=16, win=9,
                    edge_thr=55, med_size=5, face_med=9, fill=(0, 0, 0)):
    """Repaint a 256x240 scene with the line-first method.

    img        : PIL RGB image (256x240)  or path
    tight_head : if True and the source is larger than 256x240, crop the top
                 crop_frac of the (centred) frame first (head/shoulder crop).
    Returns (repainted PIL RGB 256x240, line_mask bool HxW, face_box or None).
    """
    if not isinstance(img, Image.Image):
        img = Image.open(img)
    src = img.convert("RGB")
    sw, sh = src.size

    # optional head crop only when the source is bigger than the frame
    crop = src
    if tight_head and (sw > W or sh > H):
        ch = int(round(crop_frac * sh))
        cw = min(sw, int(round(ch * (W / H))))
        cx = (sw - cw) // 2
        crop = src.crop((cx, 0, cx + cw, ch))

    cw, ch = crop.size
    # scale factor to target; max-pool lines / area-resample colour by it.
    s = min(W / cw, H / ch)
    nw, nh = max(1, int(round(cw * s))), max(1, int(round(ch * s)))
    ox, oy = (W - nw) // 2, (H - nh) // 2

    # (a) lines -> max-pool down to target
    lin = line_mask_raw(np.asarray(crop, np.uint8), delta, win, edge_thr)
    fy = max(1, int(round(ch / nh)))
    fx = max(1, int(round(cw / nw)))
    lin_small = maxpool_bool(lin, fy, fx)
    # crop the pooled mask to (nh,nw) in case of rounding
    lin_small = lin_small[:nh, :nw]
    lines = np.zeros((H, W), bool)
    lines[oy:oy + lin_small.shape[0], ox:ox + lin_small.shape[1]] = lin_small
    lines = _thin(lines)

    # (b) colour layer: median-filter (flatten) then area resample
    flat = crop.filter(ImageFilter.MedianFilter(med_size))
    color = np.array(np.asarray(flat.resize((nw, nh), Image.BOX)), np.uint8)

    # (d) face box -> extra flat pass inside the face (no gradient / no dither)
    fbox = face_box_of(np.asarray(crop, np.uint8))
    if fbox is not None:
        fx0, fy0, fx1, fy1 = fbox
        # face box in scaled coords
        sx0 = int(fx0 * nw / cw); sx1 = int(fx1 * nw / cw)
        sy0 = int(fy0 * nh / ch); sy1 = int(fy1 * nh / ch)
        if sx1 - sx0 >= 4 and sy1 - sy0 >= 4:
            face = color[sy0:sy1, sx0:sx1]
            fim = Image.fromarray(face, "RGB").filter(ImageFilter.MedianFilter(face_med))
            color[sy0:sy1, sx0:sx1] = np.asarray(fim, np.uint8)

    # (c) composite onto a 256x240 canvas
    canvas = Image.new("RGB", (W, H), crop.getpixel((0, 0)))
    canvas.paste(Image.fromarray(color, "RGB"), (ox, oy))
    comp = np.asarray(canvas, np.uint8).copy()
    comp[lines] = np.array(fill, np.uint8)

    return Image.fromarray(comp, "RGB"), lines, fbox


if __name__ == "__main__":
    import sys
    out = sys.argv[2] if len(sys.argv) > 2 else "linefirst_out.png"
    rep, lines, fbox = scene_linefirst(sys.argv[1])
    rep.save(out)
    print("line_px=%d face_box=%s -> %s" % (int(lines.sum()), fbox, out))

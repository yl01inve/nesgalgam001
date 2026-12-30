#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cmethod.py -- FCSF001 "C 法" (立繪轉 FC 的標準方法) applied at 256x240.

Faithful port of FCSF001 `docs/experiments/scripts/flux/fsface.py` / `fsfc.py`
(the `tight` / `tight_flat` modes) to nesgalgam001's 256x240 full-screen MMC5
portrait:

  1. (optional) tight head crop before resize            [G1/G2/G4]
  2. resize to 256x240 LANCZOS
  3. white background (min RGB > 225) that touches the border -> black
  4. per character, TWO palettes of 4 = [BK] + 3 colours:
        group 0 : [black] + 服裝三色 (clothing, derived from the image)
        group 1 : [black] + SKIN,  SKIN = [0x17, 0x36, 0x30]  (fixed, as game)
  5. every 8x8 tile picks the palette (OKLab nearest, summed) with lower cost
  6. Floyd-Steinberg, but the diffused error only goes to neighbours whose
     tile chose the SAME palette group (no cross-group bleed)
  7. `flat` = inside the face box, take the nearest colour only and do NOT
     diffuse error out of it  (FCSF001 `flatface`; `tight_flat` = D 法)

Difference from FCSF001: FCSF001 renders a 96x160 portrait; nesgalgam001 shows
the 立繪 full-screen at 256x240, so the same method runs at 256x240 (32x30
tiles).  No generation of any kind -- crop / resize / palette / dither only.
"""
import numpy as np
from PIL import Image

W, H = 256, 240
BK = 0x0F                      # black backdrop ($0F)
SKIN = [0x17, 0x36, 0x30]      # fixed skin ramp (same as the game / FCSF001)
TW, TH = W // 8, H // 8

# --------------------------------------------------------------------------- #
# OKLab (same colour space as FCSF001 nesimg.oklab)
# --------------------------------------------------------------------------- #
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklab_px(r, g, b):
    """OKLab of one sRGB triple (0..255) using pure Python floats."""
    lr, lg, lb = _lin(r), _lin(g), _lin(b)
    l = 0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb
    m = 0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb
    s = 0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb
    l = l ** (1.0 / 3.0) if l > 0 else 0.0
    m = m ** (1.0 / 3.0) if m > 0 else 0.0
    s = s ** (1.0 / 3.0) if s > 0 else 0.0
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklab(rgb):
    """Vectorised OKLab for an (..., 3) 0..255 array -> (..., 3)."""
    a = np.asarray(rgb, np.float64)
    c = a / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = lin @ _M1.T
    lms = np.cbrt(lms)
    return lms @ _M2.T


# --------------------------------------------------------------------------- #
# white background -> black (border-connected white, 4-connected flood fill)
# --------------------------------------------------------------------------- #
def border_white(im):
    """bool HxW: near-white pixels reachable from the image border."""
    white = (im.min(-1) > 225)
    reach = np.zeros_like(white)
    reach[0] |= white[0]; reach[-1] |= white[-1]
    reach[:, 0] |= white[:, 0]; reach[:, -1] |= white[:, -1]
    while True:
        nb = reach.copy()
        nb[1:] |= reach[:-1]; nb[:-1] |= reach[1:]
        nb[:, 1:] |= reach[:, :-1]; nb[:, :-1] |= reach[:, 1:]
        nb &= white
        if np.array_equal(nb, reach):
            return reach
        reach = nb


# --------------------------------------------------------------------------- #
# conversion
# --------------------------------------------------------------------------- #
def convert_c(img, clothing, face_box=None, flat=False, skin=None):
    """FCSF001 C 法 at 256x240.

    img      : PIL RGB 256x240
    clothing : list of 3 NES colour numbers (服裝三色); BK is prepended.
    face_box : (x0, y0, x1, y1) skin box, used only when flat=True.
    flat     : if True, no error diffusion inside face_box (D 法 / flatface).
    """
    if not isinstance(img, Image.Image) or img.mode != "RGB" or img.size != (W, H):
        raise ValueError("img must be RGB 256x240")
    skin = list(skin or SKIN)
    im = np.asarray(img, np.uint8).astype(np.float64)
    im = im.copy()
    im[border_white(im)] = 0.0

    pals = [np.array([BK] + list(clothing), np.int64),
            np.array([BK] + list(skin), np.int64)]
    pal_rgb = [np.array([_RGB[c] for c in p], np.float64) for p in pals]
    pal_lab = [oklab(pr) for pr in pal_rgb]

    # 5: per-tile palette choice by summed OKLab nearest distance
    tt = im.reshape(TH, 8, TW, 8, 3).transpose(0, 2, 1, 3, 4).reshape(TW * TH, 64, 3)
    tt_lab = oklab(tt)
    costs = []
    for pl in pal_lab:
        d = ((tt_lab[:, :, None, :] - pl[None, None, :, :]) ** 2).sum(-1)  # t,64,ncol
        costs.append(d.min(-1).sum(1))
    pm = np.array(costs).argmin(0).reshape(TH, TW)        # tile group id

    inface = np.zeros((H, W), bool)
    if flat and face_box is not None:
        x0, y0, x1, y1 = [int(max(0, min(v, d))) for v, d in
                          zip(face_box, (W, H, W, H))]
        inface[y0:y1, x0:x1] = True

    gm = np.repeat(np.repeat(pm, 8, 0), 8, 1)             # per-pixel group id
    out = np.empty((H, W, 3), np.float64)
    work = im
    # local bindings for speed
    _ok = oklab_px
    prl = [[tuple(v) for v in pal_rgb[g]] for g in (0, 1)]      # rgb per group
    pll = [[tuple(v) for v in pal_lab[g]] for g in (0, 1)]      # oklab per group
    for y in range(H):
        gmrow = gm[y]
        for x in range(W):
            g = gmrow[x]
            pl = pll[g]; pr = prl[g]
            old = work[y, x]
            ol = _ok(old[0], old[1], old[2])
            best = 0; bd = 1e18
            for i in range(4):
                l = pl[i]
                dd = (ol[0] - l[0]) ** 2 + (ol[1] - l[1]) ** 2 + (ol[2] - l[2]) ** 2
                if dd < bd:
                    bd = dd; best = i
            new = pr[best]
            out[y, x] = new
            if inface[y, x]:
                continue
            er = old[0] - new[0]; eg = old[1] - new[1]; eb = old[2] - new[2]
            if x + 1 < W and gmrow[x + 1] == g and not inface[y, x + 1]:
                work[y, x + 1, 0] += er * 0.4375
                work[y, x + 1, 1] += eg * 0.4375
                work[y, x + 1, 2] += eb * 0.4375
            if y + 1 < H:
                gn = gm[y + 1]
                if x > 0 and gn[x - 1] == g and not inface[y + 1, x - 1]:
                    work[y + 1, x - 1, 0] += er * 0.1875
                    work[y + 1, x - 1, 1] += eg * 0.1875
                    work[y + 1, x - 1, 2] += eb * 0.1875
                if gn[x] == g and not inface[y + 1, x]:
                    work[y + 1, x, 0] += er * 0.3125
                    work[y + 1, x, 1] += eg * 0.3125
                    work[y + 1, x, 2] += eb * 0.3125
                if x + 1 < W and gn[x + 1] == g and not inface[y + 1, x + 1]:
                    work[y + 1, x + 1, 0] += er * 0.0625
                    work[y + 1, x + 1, 1] += eg * 0.0625
                    work[y + 1, x + 1, 2] += eb * 0.0625
    out = np.clip(out, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB"), pm


# --- NES master palette RGB (imported lazily to keep this module standalone) - #
from nespal import RGB as _RGB  # noqa: E402

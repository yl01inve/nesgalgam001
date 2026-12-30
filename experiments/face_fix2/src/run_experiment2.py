#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_experiment2.py -- 第二批臉部轉檔實驗 (FCSF001 C 法 + 線稿重塗 + 色盤因子).

Old raw portraits only, conversion technique only (NO generation).  All groups
rendered to 256x240 (nesgalgam001 full-screen MMC5).

Groups
  A   baseline           whole + GP(global 13-colour) + Bayer dither        [硬幹 x global]
  As  baseline_scene     whole + per-scene auto palette + Bayer dither      [硬幹 x per-scene]
  G1  crop+C 法(平涂)     tight head crop + 兩色盤磁磚選組 + 同組 FS + 臉框平涂
  G2  crop+facemask      tight head crop + 上一批最佳「臉部遮罩禁抖」
  G3  nocrop+C 法(平涂)   whole + C 法 (隔離裁頭)
  G4  crop+C 法(不平涂)   tight head crop + C 法 core, 不平涂 (隔離平涂)
  G5  line_global        line-first repaint + GP palette                  [線稿 x global]
  G5p line_scene         line-first repaint + per-scene palette           [線稿 x per-scene]

Outputs under experiments/face_fix2/: in/ out/ faces/ strips/ cmp/pairs/
metrics.json  cmp/ml_manifest.json
"""
import importlib.util
import itertools
import json
import os
import random as _random
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
sys.path.insert(0, HERE)

spec = importlib.util.spec_from_file_location("nesimg", os.path.join(HERE, "nesimg.py"))
nesimg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nesimg)
import facemask          # noqa: E402
import cmethod           # noqa: E402
import linefirst         # noqa: E402
from nespal import RGB   # noqa: E402

W, H = 256, 240
GP = [15, 32, 33, 16, 15, 0, 7, 22, 15, 54, 55, 16, 15, 48, 16, 12]  # art/nes global palette
RAW_DIR = "/root/nesgalgam001/art/raw"
CROP_FRAC = 0.62

TAGS = ["A_baseline", "As_baseline_scene", "G1_crop_cflat", "G2_crop_facemask",
        "G3_nocrop_cflat", "G4_crop_cnoflat", "G5_line_global", "G5p_line_scene",
        "G5c_line_crop_scene"]
SHORT = {"A_baseline": "A", "As_baseline_scene": "As", "G1_crop_cflat": "G1",
         "G2_crop_facemask": "G2", "G3_nocrop_cflat": "G3", "G4_crop_cnoflat": "G4",
         "G5_line_global": "G5", "G5p_line_scene": "G5p", "G5c_line_crop_scene": "G5c"}
BY_SHORT = {v: k for k, v in SHORT.items()}
CROP_TAGS = {"G1_crop_cflat", "G2_crop_facemask", "G4_crop_cnoflat", "G5c_line_crop_scene"}

PAIRS = [("A", "G1"), ("A", "G2"), ("G1", "G3"), ("G1", "G4"), ("A", "G5"),
         ("G5", "G5p"), ("A", "As"), ("G5", "G1"), ("G5p", "A"), ("As", "G5p"),
         ("G5c", "A"), ("G5c", "G1"), ("G5c", "G5p")]
STRIP_CORE = ["src", "A", "G1", "G2", "G3", "G4"]
STRIP_LINE = ["src", "A", "As", "G5", "G5p", "G5c"]


# --------------------------------------------------------------------------- #
def contain_fit(path_or_im):
    im = path_or_im if isinstance(path_or_im, Image.Image) else Image.open(path_or_im)
    im = im.convert("RGB")
    w, h = im.size
    s = min(W / w, H / h)
    nw, nh = int(round(w * s)), int(round(h * s))
    small = im.resize((nw, nh), Image.LANCZOS)
    pad = im.getpixel((0, 0))
    canvas = Image.new("RGB", (W, H), pad)
    canvas.paste(small, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def head_crop_fit(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    ch = int(round(CROP_FRAC * h))
    cw = min(w, int(round(ch * (W / H))))
    x0 = (w - cw) // 2
    return im.crop((x0, 0, x0 + cw, ch)).resize((W, H), Image.LANCZOS)


def rec_from(res):
    tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    return nesimg.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])


def lab(a):
    return nesimg.rgb_to_lab(a.astype(np.float64))


def face_flat_noise(src, rec, fmask_bool):
    lum = src @ nesimg.LUMA
    pad = np.pad(lum, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
    var = np.clip((win ** 2).mean(axis=(-1, -2)) - win.mean(axis=(-1, -2)) ** 2, 0, None)
    floor = np.percentile(var[fmask_bool], 20.0) if fmask_bool.any() else 0.0
    flat = fmask_bool & (var <= max(floor, 4.0))
    if flat.sum() < 20:
        flat = fmask_bool
    ol = rec @ nesimg.LUMA
    opad = np.pad(ol, 2, mode="edge")
    owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
    res = ol - owin.mean(axis=(-1, -2))
    return float(res[flat].std())


def global_metrics(src, rec):
    d = nesimg.ciede2000(lab(src), lab(rec)).ravel()
    lum = src @ nesimg.LUMA
    pad = np.pad(lum, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
    var = np.clip((win ** 2).mean(axis=(-1, -2)) - win.mean(axis=(-1, -2)) ** 2, 0, None)
    floor = np.percentile(var, 20.0)
    ol = rec @ nesimg.LUMA
    opad = np.pad(ol, 2, mode="edge")
    owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
    res = ol - owin.mean(axis=(-1, -2))
    return float(d.mean()), float(np.percentile(d, 95.0)), float(res[var <= floor].std())


def unique_tiles_c(out_img, pm, clothing):
    a = np.asarray(out_img, np.uint8)
    pal_rgb = [np.array([RGB[cmethod.BK]] + [RGB[c] for c in clothing], np.float64),
               np.array([RGB[cmethod.BK]] + [RGB[c] for c in cmethod.SKIN], np.float64)]
    tiles = set()
    for ty in range(H // 8):
        for tx in range(W // 8):
            blk = a[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8].reshape(-1, 3).astype(np.float64)
            pal = pal_rgb[pm[ty, tx]]
            idx = ((blk[:, None, :] - pal[None, :, :]) ** 2).sum(-1).argmin(1)
            tiles.add(idx.astype(np.uint8).tobytes())
    return len(tiles)


def derive_clothing(img):
    im = np.asarray(img).reshape(-1, 3).astype(np.float64)
    mx = im.max(1); mn = im.min(1)
    r, g, b = im[:, 0], im[:, 1], im[:, 2]
    white = mn > 200; black = mx < 45
    skin = (r > 95) & (g > 40) & (b > 20) & (r > g) & (r > b) & ((mx - mn) > 12) & (np.abs(r - g) > 12)
    px = im[~(white | black | skin)]
    if len(px) < 80:
        px = im[~white]
    rng = np.random.default_rng(1)
    C, _, _ = nesimg._kmeans(px, 3, None, rng, iters=30)
    snapped = nesimg._snap_to_usable(C)
    cols = []
    for c in snapped.tolist():
        if c != cmethod.BK and c not in cols:
            cols.append(c)
    for c in list(nesimg.FALLBACK) + list(nesimg.USABLE):
        if len(cols) >= 3:
            break
        if c != cmethod.BK and c not in cols:
            cols.append(c)
    return cols[:3]


def strict_skin(im):
    r, g, b = (im[..., i].astype(np.float64) for i in range(3))
    mn = im.min(-1).astype(np.float64); mx = im.max(-1).astype(np.float64)
    return (r > 150) & (g > 110) & (b > 90) & (mn > 95) & (r > g) & (g >= b) \
        & ((r - b) > 12) & ((r - b) < 95) & ((mx - mn) < 80) & ((r - g) >= (g - b))


def pad_face_box(bb, frac=0.12):
    x0, y0, x1, y1 = [int(v) for v in bb]
    w = x1 - x0; h = y1 - y0
    px = int(frac * w) + 2; py = int(frac * h) + 2
    return (max(0, x0 - px), max(0, y0 - py), min(W, x1 + px + 1), min(H, y1 + py + 1))


def face_box_of(img):
    im = np.asarray(img, np.uint8)
    sk = strict_skin(im)
    if sk.sum() < 200:
        m, bb = facemask.face_mask(im)
        return pad_face_box(bb), m.astype(bool)
    rc = sk.sum(1); cc = sk.sum(0)
    ys = np.where(rc >= 0.30 * rc.max())[0]; xs = np.where(cc >= 0.30 * cc.max())[0]
    y0 = int(ys.min()); y1 = int(min(ys.max(), y0 + int(0.60 * H)))
    box = pad_face_box((int(xs.min()), y0, int(xs.max()), y1), 0.06)
    x0, yy0, x1, yy1 = box
    mask = sk.copy(); mask[:yy0] = False; mask[yy1:] = False
    mask[:, :x0] = False; mask[:, x1:] = False
    return box, mask


def line_stats(src, rec, fbox):
    """Line-preservation metrics: survival of source lines + face fragmentation."""
    src_lines = linefirst.line_mask_raw(src, delta=20, win=7, edge_thr=60)
    rl = rec @ nesimg.LUMA
    dark = rl < 60
    surv = float(dark[src_lines].mean()) if src_lines.any() else 0.0
    # face region: dark connected components + colour blocks
    x0, y0, x1, y1 = fbox
    fdark = np.zeros((H, W), bool); fdark[y0:y1, x0:x1] = dark[y0:y1, x0:x1]
    _, ncc = facemask._components(fdark)
    fcol = np.unique(rec[y0:y1, x0:x1].reshape(-1, 3), axis=0)
    return surv, int(ncc), int(len(fcol))


# --------------------------------------------------------------------------- #
def main(argv):
    names = argv[1:] or [os.path.splitext(f)[0] for f in sorted(os.listdir(RAW_DIR))
                         if f.startswith("ch_") and f.endswith("_smile.png")]
    names = [n[:-4] if n.endswith(".png") else n for n in names]

    for d in ("in", "out", "faces", "strips", "cmp"):
        os.makedirs(os.path.join(FFX, d), exist_ok=True)
    pair_dir = os.path.join(FFX, "cmp", "pairs"); os.makedirs(pair_dir, exist_ok=True)

    rows = []
    manifest = {"pairs": {}, "rankstrips": {}}

    for name in names:
        raw = os.path.join(RAW_DIR, name + ".png")
        whole = contain_fit(raw)
        crop = head_crop_fit(raw)
        whole.save(os.path.join(FFX, "in", name + "__whole.png"))
        crop.save(os.path.join(FFX, "in", name + "__crop.png"))

        clothing = derive_clothing(whole)
        scene_pal = nesimg.global_palette([np.asarray(whole, np.uint8)])
        wbox, wmask = face_box_of(whole)
        cbox, cmask = face_box_of(crop)
        print(f"[{name}] clothing={[hex(c) for c in clothing]} scene_pal[:6]={scene_pal[:6]} "
              f"wbox={wbox} cbox={cbox}", flush=True)

        # (rec, src, face_box, face_mask, unique_tiles)
        R = {}
        rectx = {}

        res = nesimg.convert(whole, palette=GP, dither=True)
        R["A_baseline"] = (rec_from(res), np.asarray(whole, np.uint8), wbox, wmask,
                           res["metrics"]["unique_tiles"]); rectx["A_baseline"] = res["metrics"]
        res = nesimg.convert(whole, palette=scene_pal, dither=True)
        R["As_baseline_scene"] = (rec_from(res), np.asarray(whole, np.uint8), wbox, wmask,
                                  res["metrics"]["unique_tiles"]); rectx["As_baseline_scene"] = res["metrics"]
        g1, pm1 = cmethod.convert_c(crop, clothing, face_box=cbox, flat=True)
        R["G1_crop_cflat"] = (np.asarray(g1, np.uint8), np.asarray(crop, np.uint8), cbox, cmask,
                              unique_tiles_c(g1, pm1, clothing))
        res = nesimg.convert(crop, palette=GP, mask=cmask)
        R["G2_crop_facemask"] = (rec_from(res), np.asarray(crop, np.uint8), cbox, cmask,
                                 res["metrics"]["unique_tiles"]); rectx["G2_crop_facemask"] = res["metrics"]
        g3, pm3 = cmethod.convert_c(whole, clothing, face_box=wbox, flat=True)
        R["G3_nocrop_cflat"] = (np.asarray(g3, np.uint8), np.asarray(whole, np.uint8), wbox, wmask,
                                unique_tiles_c(g3, pm3, clothing))
        g4, pm4 = cmethod.convert_c(crop, clothing, face_box=cbox, flat=False)
        R["G4_crop_cnoflat"] = (np.asarray(g4, np.uint8), np.asarray(crop, np.uint8), cbox, cmask,
                                unique_tiles_c(g4, pm4, clothing))
        g5, l5, _ = linefirst.line_first(raw, GP)
        R["G5_line_global"] = (np.asarray(g5, np.uint8), np.asarray(whole, np.uint8), wbox, wmask, None)
        g5p, l5, _ = linefirst.line_first(raw, scene_pal)
        R["G5p_line_scene"] = (np.asarray(g5p, np.uint8), np.asarray(whole, np.uint8), wbox, wmask, None)
        g5c, l5, _ = linefirst.line_first(raw, scene_pal, tight=True)
        R["G5c_line_crop_scene"] = (np.asarray(g5c, np.uint8), np.asarray(crop, np.uint8), cbox, cmask, None)

        face_imgs = {}
        for tag in TAGS:
            rec, src, fbox, fmask, utiles = R[tag]
            x0, y0, x1, y1 = fbox
            Image.fromarray(rec, "RGB").save(os.path.join(FFX, "out", f"{name}__{tag}.png"))
            Image.fromarray(rec, "RGB").resize((W * 4, H * 4), Image.NEAREST).save(
                os.path.join(FFX, "out", f"{name}__{tag}_4x.png"))
            fsrc = src[y0:y1, x0:x1]; frec = rec[y0:y1, x0:x1]
            fimg = Image.fromarray(frec).resize((frec.shape[1] * 4, frec.shape[0] * 4), Image.NEAREST)
            fimg.save(os.path.join(FFX, "faces", f"{name}__{tag}_face_4x.png"))
            face_imgs[tag] = fimg

            de = nesimg.ciede2000(lab(fsrc), lab(frec)).ravel()
            ffn = face_flat_noise(src, rec, fmask)
            gde_mean, gde_p95, gfn = global_metrics(src, rec)
            surv, ncc, ncol = line_stats(src, rec, fbox)
            ut = utiles if utiles is not None else 0
            row = dict(image=name, tag=tag, short=SHORT[tag], face_box=list(fbox),
                       face_px=int((x1 - x0) * (y1 - y0)),
                       face_de00_mean=float(de.mean()), face_de00_p95=float(np.percentile(de, 95.0)),
                       face_flat_noise=ffn, face_color_blocks=ncol,
                       line_survival=surv, face_dark_cc=ncc,
                       global_de00_mean=gde_mean, global_de00_p95=gde_p95, global_flat_noise=gfn,
                       unique_tiles=int(ut), banks=int(np.ceil(ut / 256.0)))
            rows.append(row)
            print(f"  {SHORT[tag]:4s} f_de00={row['face_de00_mean']:6.2f} f_p95={row['face_de00_p95']:6.2f} "
                  f"f_flat={ffn:6.2f} g_de00={gde_mean:6.2f} line_surv={surv:.2f} f_darkCC={ncc:3d} "
                  f"f_colors={ncol:3d}", flush=True)

        x0, y0, x1, y1 = wbox
        Image.fromarray(np.asarray(whole, np.uint8)[y0:y1, x0:x1]).resize(
            ((x1 - x0) * 4, (y1 - y0) * 4), Image.NEAREST).save(
            os.path.join(FFX, "faces", f"{name}__src_face_4x.png"))

        # ---- strips ----
        for sname, order in (("strip_core", STRIP_CORE), ("strip_line", STRIP_LINE)):
            imgs = []
            for o in order:
                pth = os.path.join(FFX, "faces", f"{name}__src_face_4x.png" if o == "src"
                                   else f"{name}__{BY_SHORT[o]}_face_4x.png")
                imgs.append(Image.open(pth))
            hmax = max(i.height for i in imgs)
            wsum = sum(i.width for i in imgs) + 12 * (len(imgs) - 1)
            strip = Image.new("RGB", (wsum, hmax), (255, 255, 255))
            x = 0
            for im in imgs:
                strip.paste(im, (x, 0)); x += im.width + 12
            sp = os.path.join(FFX, "strips", f"{name}__{sname}.png")
            strip.save(sp)
            manifest["rankstrips"][f"{name}__{sname}"] = {
                "path": sp, "groups": [o for o in order if o != "src"]}

        # ---- pairwise (equal display height, randomised sides) ----
        for a, b in PAIRS:
            ia0 = face_imgs[BY_SHORT[a]]; ib0 = face_imgs[BY_SHORT[b]]
            hh = max(ia0.height, ib0.height)
            def _up(im):
                if im.height == hh:
                    return im
                return im.resize((max(1, int(round(im.width * hh / im.height))), hh), Image.NEAREST)
            ia, ib = _up(ia0), _up(ib0)
            rng = _random.Random((hash((name, a, b)) & 0xffffffff))
            if rng.random() < 0.5:
                left, right, ltag, rtag = ia, ib, a, b
            else:
                left, right, ltag, rtag = ib, ia, b, a
            canvas = Image.new("RGB", (left.width + right.width + 16, hh), (255, 255, 255))
            canvas.paste(left, (0, 0)); canvas.paste(right, (left.width + 16, 0))
            key = f"{name}__{a}_vs_{b}"
            path = os.path.join(pair_dir, key + ".png")
            canvas.save(path)
            manifest["pairs"][key] = {"path": path, "left": ltag, "right": rtag,
                                      "pair": [a, b], "image": name}

    json.dump(rows, open(os.path.join(FFX, "metrics.json"), "w"), ensure_ascii=False, indent=2)
    json.dump(manifest, open(os.path.join(FFX, "cmp", "ml_manifest.json"), "w"),
              ensure_ascii=False, indent=2)
    print(f"\nwrote metrics.json rows={len(rows)}  pairs={len(manifest['pairs'])}  "
          f"strips={len(manifest['rankstrips'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

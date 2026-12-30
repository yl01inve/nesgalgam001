#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tune_dither.py -- staging 實驗降低抖動、提升可呈現度

對指定場景群以多組 dither 參數重轉，比較 de00 / flat_noise / tiles，
輸出 preview 與數據，供 master 整合。**不寫入 art/nes/**。

用法:
  /usr/bin/python3 tools/tune_dither.py
  /usr/bin/python3 tools/tune_dither.py --scenes title,cg__beach,class__xiaozhu_smile__c --outdir art/nes_test/dither

參數由 nesimg.convert(dither_k, dither_div, dither_t0, dither_t1) 控制:
  baseline: amp=clip(sd/6,0,1), k=18  (原 pipeline)
  候選: k ∈ {8,12,18,26}, div ∈ {4,6,8,12}
        閾值: amp=clip((sd-t0)/(t1-t0),0,1)  t0/t1 掃多組
"""
import argparse
import json
import os
import sys
import itertools
from collections import defaultdict

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import nesimg  # noqa: E402

W, H = 256, 240

# default scene set: title, cg__beach, class__xiaozhu_smile__c + 2-3 random立繪
DEFAULT_SCENES = [
    "title",
    "cg__beach",
    "class__xiaozhu_smile__c",
    "class__yizhen_smile__c",
    "gate__yuqing_smile__r",
    "music__zhihan_smile__r",
]

# 候選參數定義
# baseline + grid + threshold + no-dither
def build_param_grid():
    params = []
    # baseline (現況)
    params.append(dict(tag="baseline_k18_div6", k=18, div=6, t0=None, t1=None, dither=True))
    # no dither
    params.append(dict(tag="nodither", k=0, div=6, t0=None, t1=None, dither=False))
    # k sweep (div固定6)
    for k in [8, 12, 26]:
        # 18 已在 baseline，不重複
        params.append(dict(tag=f"k{k}_div6", k=k, div=6, t0=None, t1=None, dither=True))
    # div sweep (k固定18)
    for div in [4, 8, 12]:
        params.append(dict(tag=f"k18_div{div}", k=18, div=div, t0=None, t1=None, dither=True))
    # k x div 全矩陣（補上剩餘組合，避免重複）
    for k, div in itertools.product([8, 12, 18, 26], [4, 6, 8, 12]):
        tag = f"k{k}_div{div}"
        if any(p["tag"] == tag for p in params):
            continue
        params.append(dict(tag=tag, k=k, div=div, t0=None, t1=None, dither=True))
    # 閾值 variant: amp=clip((sd-t0)/(t1-t0),0,1)
    # t0/t1 掃 6-9 組，k 選 12,18 兩檔對照
    thresh_combos = [
        (1.0, 6.0),
        (2.0, 6.0),
        (2.0, 8.0),
        (3.0, 8.0),
        (3.0, 12.0),
        (2.0, 12.0),
        (1.5, 8.0),
        (2.5, 8.0),
    ]
    for (t0, t1) in thresh_combos:
        for k in [12, 18]:
            tag = f"k{k}_t{t0:g}-{t1:g}"
            # 避免除數重複，閾值不依 div，故 div 欄位記為 t
            params.append(dict(tag=tag, k=k, div=6, t0=t0, t1=t1, dither=True))
    return params


def convert_with_params(img, palette, p):
    if not p["dither"]:
        res = nesimg.convert(img, palette=palette, dither=False)
    else:
        res = nesimg.convert(
            img,
            palette=palette,
            dither=True,
            dither_k=p["k"],
            dither_div=p["div"],
            dither_t0=p["t0"],
            dither_t1=p["t1"],
        )
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="staging dither tuning")
    ap.add_argument("--scenes", default=",".join(DEFAULT_SCENES),
                    help="逗號分隔的 scene names (不含 .png)")
    ap.add_argument("--scenes-dir", default=os.path.join(ROOT, "art/scenes"))
    ap.add_argument("--palette", default=os.path.join(ROOT, "art/nes/palette.json"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "art/nes_test/dither"))
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 個 scene (debug)")
    args = ap.parse_args(argv)

    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    if args.limit:
        scenes = scenes[:args.limit]

    palette = json.load(open(args.palette))
    print(f"palette={palette} from {args.palette}")
    print(f"scenes={scenes} ({len(scenes)})")
    os.makedirs(args.outdir, exist_ok=True)

    params = build_param_grid()
    print(f"param sets: {len(params)}")
    for p in params:
        print(f"  {p['tag']:20s} k={p['k']} div={p['div']} t0={p['t0']} t1={p['t1']} dither={p['dither']}")

    # load images
    imgs = {}
    for name in scenes:
        path = os.path.join(args.scenes_dir, name + ".png")
        if not os.path.isfile(path):
            print(f"[WARN] missing {path}, skip", file=sys.stderr)
            continue
        imgs[name] = Image.open(path).convert("RGB")
        assert imgs[name].size == (W, H), f"{name} size {imgs[name].size} != {(W,H)}"

    # run
    # results[name][tag] = metrics
    results = defaultdict(dict)
    all_metrics = []  # flat list for json
    for name, img in imgs.items():
        print(f"\n== {name} ==")
        for p in params:
            tag = p["tag"]
            res = convert_with_params(img, palette, p)
            m = res["metrics"]
            results[name][tag] = m
            # reconstruct preview
            tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8).reshape(-1, 16) if res["tiles"] else np.zeros((0,16),np.uint8)
            rec = nesimg.reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])
            prev = Image.fromarray(rec, "RGB")
            out_path = os.path.join(args.outdir, f"{name}__{tag}_4x.png")
            prev.resize((W*4, H*4), Image.NEAREST).save(out_path)
            # also save 1x for reference? spec says _4x only, but keep _prev for debugging if needed
            # print line
            print(f"  {tag:20s} de00={m['de00_mean']:.3f} p95={m['de00_p95']:.3f} flat={m['flat_noise']:.3f} tiles={m['unique_tiles']:3d} -> {os.path.basename(out_path)}")
            all_metrics.append(dict(scene=name, tag=tag, k=p["k"], div=p["div"], t0=p["t0"], t1=p["t1"], dither=p["dither"], metrics=m, preview=out_path))

    # save json
    json_path = os.path.join(args.outdir, "metrics.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(dict(palette=palette, scenes=scenes, params=params, results=all_metrics), f, ensure_ascii=False, indent=2)
    print(f"\n已寫入 {json_path} ({len(all_metrics)} records)")

    # also csv for easy viewing
    csv_path = os.path.join(args.outdir, "metrics.csv")
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("scene,tag,k,div,t0,t1,dither,de00_mean,de00_p95,flat_noise,unique_tiles,banks,preview\n")
        for r in all_metrics:
            m = r["metrics"]
            f.write(f"{r['scene']},{r['tag']},{r['k']},{r['div']},{r['t0']},{r['t1']},{r['dither']},{m['de00_mean']:.4f},{m['de00_p95']:.4f},{m['flat_noise']:.4f},{m['unique_tiles']},{m['banks']},{r['preview']}\n")
    print(f"已寫入 {csv_path}")

    # per-scene summary table (markdown fragment)
    # find best per scene by criteria: flat_noise ↓, de00 not worse (+0.3 tolerance), tiles not explode (+10%)
    # we will print candidate ranking but not auto-pick global best here (report step does)
    print("\n--- per-scene best candidates (flat_noise ↓, de00 ≤ baseline+0.5, tiles ≤ baseline*1.1) ---")
    for name in scenes:
        if name not in results:
            continue
        base = results[name].get("baseline_k18_div6")
        if not base:
            continue
        cands = []
        for p in params:
            tag = p["tag"]
            if tag == "baseline_k18_div6":
                continue
            m = results[name][tag]
            # filter condition for reference
            de_ok = m["de00_mean"] <= base["de00_mean"] + 0.5
            tile_ok = m["unique_tiles"] <= int(base["unique_tiles"] * 1.2)  # allow 20%
            flat_better = m["flat_noise"] < base["flat_noise"] - 0.05
            cands.append((m["flat_noise"], tag, m, de_ok, tile_ok, flat_better))
        cands.sort(key=lambda x: x[0])
        print(f"\n{name}: baseline flat={base['flat_noise']:.3f} de00={base['de00_mean']:.3f} tiles={base['unique_tiles']}")
        for flat, tag, m, de_ok, tile_ok, better in cands[:5]:
            flag = "★" if (de_ok and tile_ok and better) else " "
            print(f" {flag} {tag:20s} flat={m['flat_noise']:.3f} ({m['flat_noise']-base['flat_noise']:+.3f}) de00={m['de00_mean']:.3f} ({m['de00_mean']-base['de00_mean']:+.3f}) tiles={m['unique_tiles']} ({m['unique_tiles']-base['unique_tiles']:+d}) de_ok={de_ok} tile_ok={tile_ok}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

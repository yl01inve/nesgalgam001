#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aggregate.py -- combine objective metrics + multimodal results into tables.

 - objective: metrics.json (face dE00, face_flat_noise, tiles)
 - rankstrip : mean rank position per method (1 = clearest) + defect tallies
 - pairwise  : win/loss/tie per method (forced choice, both models, all images)
Writes face_score_table.json and prints markdown tables.
"""
import json
import os
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
TAGS = ["A_baseline", "B_bayer12", "C_facemask_nodither", "D_nodither",
        "E_facefirst_palette", "F_edgeboost"]
DEFECTS = ["eyes_broken", "mouth_unclear", "nose_mushy", "skin_blotchy", "dither_noise_on_face"]


def main():
    rows = json.load(open(os.path.join(FFX, "metrics.json")))
    ml = json.load(open(os.path.join(FFX, "ml_scores.json")))

    # objective
    obj = collections.defaultdict(list)
    for r in rows:
        obj[r["tag"]].append(r)
    objsum = {}
    for t in TAGS:
        rs = obj[t]
        n = len(rs)
        objsum[t] = dict(
            face_de00=round(sum(x["face_de00_mean"] for x in rs) / n, 3),
            face_de00_p95=round(sum(x["face_de00_p95"] for x in rs) / n, 3),
            face_flat=round(sum(x["face_flat_noise"] for x in rs) / n, 3),
            glob_de00=round(sum(x["global_de00_mean"] for x in rs) / n, 3),
            tiles=round(sum(x["unique_tiles"] for x in rs) / n, 1),
            banks=rs[0]["banks"])

    # rankstrip
    pos = collections.defaultdict(list)
    defect = {t: collections.Counter() for t in TAGS}
    rk_seen = 0
    for key, v in ml["rankstrips"].items():
        p = v.get("parsed")
        if not p or "ranking" not in p:
            continue
        rank = [t for t in p["ranking"] if t in TAGS]
        for i, t in enumerate(rank):
            pos[t].append(i + 1)
        rk_seen += 1
        for t, d in (p.get("defects") or {}).items():
            if t in TAGS and isinstance(d, dict):
                for k in DEFECTS:
                    if d.get(k) is True:
                        defect[t][k] += 1
    mean_rank = {t: round(sum(pos[t]) / len(pos[t]), 2) if pos[t] else None for t in TAGS}

    # pairwise
    win = collections.Counter(); loss = collections.Counter(); tie = collections.Counter()
    pw_seen = 0
    for key, v in ml["pairs"].items():
        p = v.get("parsed")
        if not p:
            continue
        c = p.get("clearer")
        left, right = v["left"], v["right"]
        pw_seen += 1
        if c == "LEFT":
            win[left] += 1; loss[right] += 1
        elif c == "RIGHT":
            win[right] += 1; loss[left] += 1
        else:
            tie[left] += 1; tie[right] += 1
    winrate = {}
    for t in TAGS:
        w, l, ti = win[t], loss[t], tie[t]
        dec = w + l
        winrate[t] = dict(wins=w, losses=l, ties=ti,
                          winrate=round(w / dec, 3) if dec else None)

    table = []
    for t in TAGS:
        d = defect[t]
        table.append(dict(
            method=t,
            face_de00=objsum[t]["face_de00"],
            face_de00_p95=objsum[t]["face_de00_p95"],
            face_flat_noise=objsum[t]["face_flat"],
            global_de00=objsum[t]["glob_de00"],
            tiles=objsum[t]["tiles"], banks=objsum[t]["banks"],
            ml_mean_rank=mean_rank[t],
            ml_pair_winrate=winrate[t]["winrate"],
            pair_wins=winrate[t]["wins"], pair_losses=winrate[t]["losses"], pair_ties=winrate[t]["ties"],
            defects={k: d[k] for k in DEFECTS}))

    out = {"methods": table, "rankstrip_n": rk_seen, "pair_n": pw_seen,
           "models": ["deepseek", "muse"]}
    json.dump(out, open(os.path.join(FFX, "face_score_table.json"), "w"),
              ensure_ascii=False, indent=2)

    print("# objective")
    print(f"{'method':22s} {'face_dE00':>9s} {'dE95':>7s} {'face_flat':>9s} {'glob_dE00':>9s} {'tiles':>6s}")
    for t in TAGS:
        o = objsum[t]
        print(f"{t:22s} {o['face_de00']:9.3f} {o['face_de00_p95']:7.2f} {o['face_flat']:9.3f} {o['glob_de00']:9.3f} {o['tiles']:6.1f}")
    print("\n# multimodal (rankstrip n=%d, pair n=%d)" % (rk_seen, pw_seen))
    print(f"{'method':22s} {'meanRank':>8s} {'winrate':>8s} {'W':>3s} {'L':>3s} {'T':>3s}  defects(eyes/mouth/nose/skin/dither)")
    for t in TAGS:
        w = winrate[t]; d = defect[t]
        mr = mean_rank[t]
        print(f"{t:22s} {str(mr):>8s} {str(w['winrate']):>8s} {w['wins']:>3d} {w['losses']:>3d} {w['ties']:>3d}  "
              f"{d['eyes_broken']}/{d['mouth_unclear']}/{d['nose_mushy']}/{d['skin_blotchy']}/{d['dither_noise_on_face']}")
    print("\nwrote face_score_table.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

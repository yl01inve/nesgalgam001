#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aggregate2.py -- summarise metrics.json + ml_scores/aggregate.json."""
import json
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)

GROUPS = ["A", "As", "G1", "G2", "G3", "G4", "G5", "G5p", "G5c"]
DEFECT_KEYS = ["eyes_broken", "mouth_unclear", "nose_mushy", "skin_blotchy", "dither_noise_on_face"]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def main():
    rows = json.load(open(os.path.join(FFX, "metrics.json")))
    ml = json.load(open(os.path.join(FFX, "ml_scores", "aggregate.json")))

    by = defaultdict(list)
    for r in rows:
        by[r["short"]].append(r)

    metric = {}
    for g in GROUPS:
        rs = by[g]
        metric[g] = {
            "face_de00_mean": mean([r["face_de00_mean"] for r in rs]),
            "face_de00_p95": mean([r["face_de00_p95"] for r in rs]),
            "face_flat_noise": mean([r["face_flat_noise"] for r in rs]),
            "line_survival": mean([r["line_survival"] for r in rs]),
            "face_color_blocks": mean([r["face_color_blocks"] for r in rs]),
            "face_dark_cc": mean([r["face_dark_cc"] for r in rs]),
            "global_de00_mean": mean([r["global_de00_mean"] for r in rs]),
            "n": len(rs),
        }

    # ---- pairwise win rates ----
    wins = defaultdict(int); losses = defaultdict(int); ties = defaultdict(int)
    per_pair = defaultdict(lambda: defaultdict(int))   # pairkey -> group -> wins
    pair_tot = defaultdict(int)
    for key, e in ml["pairs"].items():
        p = e.get("parsed") or {}
        c = (p.get("clearer") or "").upper()
        L, R = e["left"], e["right"]
        pk = "{}_vs_{}".format(*e["pair"]) if e["pair"][0] < e["pair"][1] else \
             "{}_vs_{}".format(e["pair"][1], e["pair"][0])
        if c == "LEFT":
            wins[L] += 1; losses[R] += 1; per_pair[pk][L] += 1; pair_tot[pk] += 1
        elif c == "RIGHT":
            wins[R] += 1; losses[L] += 1; per_pair[pk][R] += 1; pair_tot[pk] += 1
        else:
            ties[L] += 1; ties[R] += 1

    winrate = {}
    for g in GROUPS:
        d = wins[g] + losses[g]
        winrate[g] = {"wins": wins[g], "losses": losses[g], "ties": ties[g],
                      "winrate": round(wins[g] / d, 3) if d else None}

    # ---- defect checklist ----
    defects = defaultdict(lambda: defaultdict(int))   # group -> flag -> count
    nrank = defaultdict(int)
    for key, e in ml["rankstrips"].items():
        p = e.get("parsed") or {}
        df = p.get("defects") or {}
        for g in GROUPS:
            if g in df:
                nrank[g] += 1
                for k in DEFECT_KEYS:
                    if df[g].get(k):
                        defects[g][k] += 1
    defect_summary = {}
    for g in GROUPS:
        d = defects[g]
        total = sum(d.get(k, 0) for k in DEFECT_KEYS)
        defect_summary[g] = {"total_defects": total, "n_judged": nrank[g],
                             **{k: d.get(k, 0) for k in DEFECT_KEYS}}

    out = {"metric": metric, "winrate": winrate, "defects": defect_summary,
           "pairs": {k: dict(v) for k, v in per_pair.items()},
           "pair_totals": dict(pair_tot)}
    json.dump(out, open(os.path.join(FFX, "summary.json"), "w"), ensure_ascii=False, indent=2)

    # ---- print ----
    print("== per-group means (4 images) ==")
    print(f"{'grp':5s}{'f_de00':>8s}{'f_p95':>8s}{'f_flat':>8s}{'line_surv':>10s}"
          f"{'f_colors':>9s}{'f_darkCC':>9s}{'g_de00':>8s}")
    for g in GROUPS:
        m = metric[g]
        print(f"{g:5s}{m['face_de00_mean']:8.2f}{m['face_de00_p95']:8.2f}{m['face_flat_noise']:8.2f}"
              f"{m['line_survival']:10.2f}{m['face_color_blocks']:9.1f}{m['face_dark_cc']:9.1f}"
              f"{m['global_de00_mean']:8.2f}")
    print("\n== pairwise win rate (all pairs+models) ==")
    for g in GROUPS:
        w = winrate[g]
        print(f"{g:5s} W{w['wins']:3d} L{w['losses']:3d} T{w['ties']:3d}  winrate={w['winrate']}")
    print("\n== key head-to-head (group: wins in that pair) ==")
    for pk in sorted(pair_tot):
        print(f"  {pk:12s} total={pair_tot[pk]:2d}  {dict(per_pair[pk])}")
    print("\n== defect totals (out of judged) ==")
    for g in GROUPS:
        d = defect_summary[g]
        print(f"{g:5s} total={d['total_defects']:3d}  " +
              " ".join(f"{k.split('_')[0]}={d[k]}" for k in DEFECT_KEYS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

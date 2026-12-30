#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ml_score.py -- multimodal face-clarity scoring via the local gateway.

Two probes, both run for deepseek and muse:
  1) rankstrip  -> per-method ranking + defect checklist (JSON)
  2) pairs      -> pairwise forced choice "which face is clearer, LEFT or RIGHT"

Writes incrementally to scores_raw/ and aggregates to ml_scores.json so a
timeout/interrupt keeps progress.

usage: python3 ml_score.py [--models deepseek muse] [--only SUBSTR] [--kind rank|pair|all]
"""
import argparse
import base64
import glob
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
CMP = os.path.join(FFX, "cmp")
RAW = os.path.join(FFX, "scores_raw")
GATEWAY = "http://127.0.0.1:21000/v1/chat/completions"
TIMEOUT = 240

RANK_PROMPT = (
    "這是同一張 NES 立繪在 6 種不同轉檔手法下的臉部放大對照，"
    "由左至右依序標示為：src(orig), A_baseline, B_bayer12, C_facemask_nodither, "
    "D_nodither, E_facefirst_palette, F_edgeboost。"
    "最左邊的 src(orig) 是原始參考圖，不用評價它；請只針對後 6 個轉檔方法 "
    "A_baseline,B_bayer12,C_facemask_nodither,D_nodither,E_facefirst_palette,F_edgeboost "
    "評估『臉部清晰度』標準：眼/眉是否連續可辨識、嘴形是否可辨、鼻影是否糊掉、"
    "膚色是否斑駁、有沒有抖色(dither)雜點蓋住臉。\n"
    "只輸出一個 JSON（不要多餘文字）：\n"
    '{"ranking": ["<最清楚>", "...6個tag...", "<最不清楚>"], "best": "<tag>", "worst": "<tag>", '
    '"defects": {"<tag>": {"eyes_broken": true/false, "mouth_unclear": true/false, '
    '"nose_mushy": true/false, "skin_blotchy": true/false, "dither_noise_on_face": true/false, '
    '"comment": "<一句話>"}, ...6個tag各一...}}'
)

PAIR_PROMPT = (
    "這是同一角色的臉部在兩種不同 NES 轉檔手法下的放大對照（左邊一張、右邊一張）。"
    "請只判斷『哪一邊的臉部較清楚』，標準：眼/眉是否連續可辨識、嘴形是否可辨、鼻影是否糊、"
    "膚色是否斑駁、有沒有抖色雜點蓋臉。\n"
    '只輸出一個 JSON（不要多餘文字）：{"clearer": "LEFT"|"RIGHT"|"tie", "reason": "<一句話>"}'
)


def b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def call(model, img_b64, prompt):
    body = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img_b64}}]}]}
    data = json.dumps(body).encode()
    req = urllib.request.Request(GATEWAY, data, {"Content-Type": "application/json"})
    t0 = time.time()
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                j = json.loads(r.read().decode())
                txt = j.get("choices", [{}])[0].get("message", {}).get("content", "")
                return {"ok": True, "elapsed": round(time.time() - t0, 1),
                        "text": txt, "attempt": attempt}
        except Exception as e:
            if attempt == 1:
                time.sleep(2); continue
            return {"ok": False, "elapsed": round(time.time() - t0, 1),
                    "text": None, "error": f"{type(e).__name__}: {e}"}


def extract_json(txt):
    if not txt:
        return None
    # strip ```json fences
    s = txt.strip()
    s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    # find first { ... last }
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j < 0:
        return None
    try:
        return json.loads(s[i:j + 1])
    except Exception:
        return None


def _do_one(model, kind, key, path, prompt):
    res = call(model, b64(path), prompt)
    parsed = extract_json(res.get("text"))
    os.makedirs(RAW, exist_ok=True)
    json.dump({"model": model, "kind": kind, "key": key, "path": path,
               "raw": res, "parsed": parsed},
              open(os.path.join(RAW, f"{key}__{model}__{kind}.json"), "w"),
              ensure_ascii=False, indent=2)
    print(f"[{kind}] {key}__{model:9s} ok={res['ok']} {res['elapsed']}s "
          f"-> {((parsed or {}).get('best') or (parsed or {}).get('clearer'))}", flush=True)
    return kind, key, model, parsed, res


def run_kind(kind, models, manifest, only=None, workers=6):
    from concurrent.futures import ThreadPoolExecutor
    tasks = []
    if kind in ("rank", "all"):
        for name, path in manifest["rankstrips"].items():
            if only and only not in name:
                continue
            for m in models:
                tasks.append(("rank", name, path, RANK_PROMPT, m))
    if kind in ("pair", "all"):
        for key, info in manifest["pairs"].items():
            if only and only not in key:
                continue
            for m in models:
                tasks.append(("pair", key, info["path"], PAIR_PROMPT, m))
    results = {"rankstrips": {}, "pairs": {}}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_do_one, m, k, key, path, prompt)
                for (k, key, path, prompt, m) in tasks]
        for f in futs:
            kind_, key, model, parsed, res = f.result()
            if kind_ == "rank":
                results["rankstrips"][f"{key}__{model}"] = {
                    "model": model, "image": key, "parsed": parsed,
                    "ok": res["ok"], "elapsed": res["elapsed"]}
            else:
                info = manifest["pairs"][key]
                results["pairs"][f"{key}__{model}"] = {
                    "model": model, "key": key, "left": info["left"],
                    "right": info["right"], "pair": info["pair"],
                    "parsed": parsed, "ok": res["ok"], "elapsed": res["elapsed"]}
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["deepseek", "muse"])
    ap.add_argument("--kind", default="all", choices=["rank", "pair", "all"])
    ap.add_argument("--only", default=None)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    manifest = json.load(open(os.path.join(CMP, "ml_manifest.json")))
    results = run_kind(a.kind, a.models, manifest, a.only, a.workers)
    out = os.path.join(FFX, "ml_scores.json")
    if os.path.exists(out):
        old = json.load(open(out))
        for k in ("rankstrips", "pairs"):
            old.setdefault(k, {}).update(results.get(k, {}))
        results = old
    json.dump(results, open(out, "w"), ensure_ascii=False, indent=2)
    print("wrote ml_scores.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ml_score2.py -- multimodal 清晰度 scoring for face_fix2 via the local gateway.

  rank : per image, the 5-group strip -> ranking + per-group defect checklist
  pair : per unordered pair (10/image) -> forced choice "which face clearer"

Both probes run for deepseek and muse.  Raw responses -> ml_scores/,
aggregate -> ml_scores/aggregate.json.

usage: python3 ml_score2.py [--models deepseek muse] [--kind rank|pair|all] [--only SUBSTR]
"""
import argparse
import base64
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
CMP = os.path.join(FFX, "cmp")
RAW = os.path.join(FFX, "ml_scores")
GATEWAY = "http://127.0.0.1:21000/v1/chat/completions"
TIMEOUT = 240

GROUPS = ["A", "G1", "G2", "G3", "G4"]


def rank_prompt(groups):
    glist = ",".join(groups)
    return (
        f"這是同一張 NES 立繪在 {len(groups)} 種不同轉檔手法下的『臉部』放大對照，由左至右依序為 "
        f"src(原圖, 最左), {glist}。最左邊的 src 是原始參考圖，不用評價它。"
        f"請只針對後 {len(groups)} 個方法 {glist} 評估『臉部清晰度』：眼/眉是否連續可辨識、"
        "嘴形是否可辨、鼻影是否糊掉、膚色是否斑駁、有沒有抖色(dither)雜點蓋住臉。\n"
        "只輸出一個 JSON（不要多餘文字）：\n"
        '{"ranking": ["<最清楚>","...依序列出全部tag...","<最不清楚>"], "worst": "<tag>", '
        '"defects": {"<tag>": {"eyes_broken": true/false, "mouth_unclear": true/false, '
        '"nose_mushy": true/false, "skin_blotchy": true/false, "dither_noise_on_face": true/false, '
        f'"comment": "<一句話>"}}, ...每個tag（{glist}）各一...}}'
    )

PAIR_PROMPT = (
    "這是同一角色的『臉部』在兩種不同 NES 轉檔手法下的放大對照（左邊一張、右邊一張）。"
    "兩張顯示大小相同。請只判斷『哪一邊的臉部較清楚』，標準：眼/眉是否連續可辨識、"
    "嘴形是否可辨、鼻影是否糊、膚色是否斑駁、有沒有抖色雜點蓋臉。\n"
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
                return {"ok": True, "elapsed": round(time.time() - t0, 1), "text": txt,
                        "attempt": attempt}
        except Exception as e:
            if attempt == 1:
                time.sleep(2)
                continue
            return {"ok": False, "elapsed": round(time.time() - t0, 1), "text": None,
                    "error": f"{type(e).__name__}: {e}"}


def extract_json(txt):
    if not txt:
        return None
    s = txt.strip()
    s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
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
    json.dump({"model": model, "kind": kind, "key": key, "path": path, "raw": res,
               "parsed": parsed},
              open(os.path.join(RAW, f"{key}__{model}__{kind}.json"), "w"),
              ensure_ascii=False, indent=2)
    tag = (parsed or {}).get("the best") or (parsed or {}).get("clearer") or \
          ((parsed or {}).get("ranking") or [None])[0]
    print(f"[{kind}] {key}__{model:8s} ok={res['ok']} {res['elapsed']}s -> {tag}", flush=True)
    return kind, key, model, parsed, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["deepseek", "muse"])
    ap.add_argument("--kind", default="all", choices=["rank", "pair", "all"])
    ap.add_argument("--only", default=None)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    man = json.load(open(os.path.join(CMP, "ml_manifest.json")))

    tasks = []
    if a.kind in ("rank", "all"):
        for name, info in man["rankstrips"].items():
            if a.only and a.only not in name:
                continue
            path = info["path"] if isinstance(info, dict) else info
            groups = info.get("groups", GROUPS) if isinstance(info, dict) else GROUPS
            for m in a.models:
                tasks.append(("rank", name, path, rank_prompt(groups), m))
    if a.kind in ("pair", "all"):
        for key, info in man["pairs"].items():
            if a.only and a.only not in key:
                continue
            for m in a.models:
                tasks.append(("pair", key, info["path"], PAIR_PROMPT, m))

    results = {"rankstrips": {}, "pairs": {}}
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(_do_one, m, k, key, path, prompt)
                for (k, key, path, prompt, m) in tasks]
        for f in futs:
            kind_, key, model, parsed, res = f.result()
            if kind_ == "rank":
                results["rankstrips"][f"{key}__{model}"] = {
                    "model": model, "image": key, "parsed": parsed, "ok": res["ok"],
                    "elapsed": res["elapsed"]}
            else:
                info = man["pairs"][key]
                results["pairs"][f"{key}__{model}"] = {
                    "model": model, "key": key, "left": info["left"], "right": info["right"],
                    "pair": info["pair"], "image": info["image"], "parsed": parsed,
                    "ok": res["ok"], "elapsed": res["elapsed"]}
    out = os.path.join(RAW, "aggregate.json")
    if os.path.exists(out):
        old = json.load(open(out))
        for k in ("rankstrips", "pairs"):
            old.setdefault(k, {}).update(results.get(k, {}))
        results = old
    json.dump(results, open(out, "w"), ensure_ascii=False, indent=2)
    print("wrote ml_scores/aggregate.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

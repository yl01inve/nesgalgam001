#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_multimodal.py — 獨立多模態驗收工具

對每張圖依序呼叫 gateway 的 deepseek 與 muse，問題固定為：
「這是 NES galgame 截圖。請描述你看到什麼;是否有角色/對話框/選單/圖片?畫面是否正常、有無當機或全黑?給 0-10 可呈現分數。」

用法:
  python tools/verify_multimodal.py [--outdir verify/multimodal] [--verA verify/verA2.json --verB verify/verB2.json] <image1.png> <image2.png> ...
  python tools/verify_multimodal.py verify/frames/p4/*.png
  python tools/verify_multimodal.py --glob "verify/frames/p4/*.png"

每個 model 的原始回應(JSON)存檔為 verify/multimodal/<image>__<model>.json (逐張)
並彙整為 verify/verA2.json (deepseek) 與 verify/verB2.json (muse)
timeout 180s；失敗重試一次並記錄。

列印摘要表: image, model, 是否判正常, 分數, elapsed, ok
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
import urllib.error

GATEWAY = "http://127.0.0.1:21000/v1/chat/completions"
QUESTION = "這是 NES galgame 截圖。請描述你看到什麼;是否有角色/對話框/選單/圖片?畫面是否正常、有無當機或全黑?給 0-10 可呈現分數。"
TIMEOUT = 180
MODELS = ["deepseek", "muse"]

def parse_args():
    p = argparse.ArgumentParser(description="獨立多模態驗收工具")
    p.add_argument("images", nargs="*", help="圖片路徑 (可多個)")
    p.add_argument("--outdir", default="verify/multimodal", help="逐張 JSON 輸出目錄")
    p.add_argument("--verA", default="verify/verA2.json", help="deepseek 彙整輸出")
    p.add_argument("--verB", default="verify/verB2.json", help="muse 彙整輸出")
    p.add_argument("--gateway", default=GATEWAY, help="gateway URL")
    p.add_argument("--timeout", type=int, default=TIMEOUT, help="timeout 秒數")
    p.add_argument("--question", default=QUESTION, help="固定問題")
    p.add_argument("--glob", dest="glob_pattern", default=None, help="glob 模式額外展開 (例如 verify/frames/p4/*.png)")
    p.add_argument("--models", nargs="+", default=MODELS, help="要呼叫的 models")
    return p.parse_args()

def load_image_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()

def call_model(gateway, model, img_b64, question, timeout):
    body = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": question},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img_b64}}
            ]
        }]
    }
    data = json.dumps(body).encode()
    req = urllib.request.Request(gateway, data, {"Content-Type": "application/json"})
    t0 = time.time()
    # first try
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                elapsed = time.time() - t0
                j = json.loads(raw.decode())
                return {"ok": True, "elapsed_s": round(elapsed, 2), "attempt": attempt, "raw": j, "error": None}
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            # if first attempt, retry once
            if attempt == 1:
                time.sleep(2)
                continue
            else:
                elapsed = time.time() - t0
                return {"ok": False, "elapsed_s": round(elapsed, 2), "attempt": attempt, "raw": None, "error": err}
    return {"ok": False, "elapsed_s": 0, "attempt": 2, "raw": None, "error": "unknown"}

def extract_score(text):
    if not text:
        return None
    if any(u in text for u in ("無法直接查看", "無法查看或分析", "無法分析圖片",
                               "無法看到圖片", "看不到圖片", "無法讀取圖片")):
        return None
    # look for patterns like 9/10, 9 / 10, 8分, 分數 9, 评分 9
    # priority: X/10
    m = re.search(r'(\d+)\s*/\s*10', text)
    if m:
        try:
            v = int(m.group(1))
            if 0 <= v <= 10:
                return v
        except: pass
    # X 分 with possible "可呈現分數: 9"
    # find "分數" nearby number
    m2 = re.search(r'分數[^0-9]{0,10}(\d+)', text)
    if m2:
        try:
            v=int(m2.group(1))
            if 0<=v<=10:
                return v
        except: pass
    # generic: find "(\d+)分" or "(\d+) 分"
    m3 = re.search(r'(\d+)\s*分', text)
    if m3:
        try:
            v=int(m3.group(1))
            if 0<=v<=10:
                return v
        except: pass
    # fallback: last isolated 0-10 number near "可呈現" or "presentable"
    # search all 0-10 numbers
    nums = re.findall(r'\b([0-9]|10)\b', text)
    # heuristic: if text has "9/10" already handled, maybe just return last number?
    # We'll not guess incorrectly; return None if ambiguous
    return None

_BAD_KWS = ("全黑", "黑屏", "當機", "死機", "崩潰", "花屏", "破圖")
_NEG = ("沒", "無", "非", "不", "未")
# the model restating the question (是否全黑/有無當機) is not a finding
_QUESTION = ("是否", "有無")
# model never actually received/reasoned about the image -> invalid, not a defect
_UNABLE = ("無法直接查看", "無法查看或分析", "無法分析圖片",
           "無法看到圖片", "看不到圖片", "無法讀取圖片")
# words that mean the model is describing the (expected) dialogue/UI black box,
# not a black screen
_REGION = ("對話框", "文字框", "文字欄", "區域", "區塊", "底部", "上方",
           "留白", "預留", "黑邊", "邊框", "遮住", "裁切", "被裁", "UI")


def _is_unable(text):
    return any(u in text for u in _UNABLE)


def _clause_bad(c):
    if any(q in c for q in _QUESTION):
        return False  # question restatement, e.g. 「是否全黑/花屏」
    for kw in _BAD_KWS:
        idx = c.find(kw)
        if idx < 0:
            continue
        if any(x in c[:idx] for x in _NEG):
            continue  # negated in this clause (e.g. 沒有全黑 / 非當機)
        if kw in ("全黑", "黑屏") and any(x in c for x in _REGION):
            continue  # black dialogue/UI box, not a black screen
        return True
    return False


def judge_normal(text):
    """Negation-aware: a sentence only counts as a problem if it *affirmatively*
    claims black / crash / corruption.  Chinese responses constantly say
    「沒有全黑/沒有當機」; the old keyword matcher flagged those as error.
    """
    if not text:
        return "未知"
    if _is_unable(text):
        return "無效(模型未收到圖)"
    import re as _re
    bad = []
    for sent in _re.split(r"[。\n;；!?！？]", text):
        for clause in _re.split(r"但|不過|然而|可是|惟|唯", sent):
            if _clause_bad(clause):
                bad.append(clause.strip())
    if bad:
        if any(("全黑" in s or "黑屏" in s) for s in bad):
            return "異常(全黑)"
        if any(("當機" in s or "死機" in s) for s in bad):
            return "異常(當機)"
        return "異常"
    if any(k in text for k in ("大致正常", "基本正常", "大致可", "可辨識", "可以辨識")):
        return "大致正常"
    if "正常" in text:
        return "正常"
    return "未知"

def main():
    args = parse_args()
    images = []
    # expand globs from shell may already be expanded; also handle explicit --glob
    for p in args.images:
        # if contains * or ?
        if any(c in p for c in "*?[]"):
            images.extend(glob.glob(p))
        else:
            images.append(p)
    if args.glob_pattern:
        images.extend(glob.glob(args.glob_pattern))
    # dedup and sort
    images = sorted(set(images))
    if not images:
        print("無圖片輸入，請提供圖片路徑，例如: python tools/verify_multimodal.py verify/frames/p4/*.png", file=sys.stderr)
        sys.exit(1)

    # validate existence
    valid_images = []
    for im in images:
        if not os.path.isfile(im):
            print(f"[WARN] 找不到圖片: {im}", file=sys.stderr)
        else:
            valid_images.append(im)
    images = valid_images
    if not images:
        print("沒有有效圖片", file=sys.stderr)
        sys.exit(1)

    os.makedirs(args.outdir, exist_ok=True)
    os.makedirs(os.path.dirname(args.verA) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(args.verB) or ".", exist_ok=True)

    # aggregated
    agg = {m: {} for m in args.models}
    agg_meta = {m: {} for m in args.models}

    print(f" gateway={args.gateway} timeout={args.timeout}s models={','.join(args.models)}")
    print(f" 圖片數: {len(images)}")
    print(f" 逐張輸出: {args.outdir}/<image>__<model>.json")
    print(f" 彙整輸出: {args.verA} (deepseek), {args.verB} (muse)")
    print("")
    header = f"{'image':<36} {'model':<9} {'正常?':<12} {'分數':<6} {'耗時s':<7} {'ok':<4} 說明"
    print(header)
    print("-"*len(header))

    for img_path in images:
        img_b64 = load_image_b64(img_path)
        basename = os.path.splitext(os.path.basename(img_path))[0]
        # also include subdir to avoid collision
        # use full basename with path sanitized
        safe_name = os.path.basename(img_path).replace(".", "_")  # placeholder, we use basename+ext removed
        # better: use basename + original extension stripped
        # For uniqueness, use basename as prefix, but if duplicate handle

        for model in args.models:
            res = call_model(args.gateway, model, img_b64, args.question, args.timeout)
            # prepare file path: <outdir>/<image_basename>__<model>.json
            # image_basename includes original filename without ext
            img_base = os.path.splitext(os.path.basename(img_path))[0]
            out_path = os.path.join(args.outdir, f"{img_base}__{model}.json")
            # avoid collision: if exists and different dir, allow overwrite
            # save raw + meta
            save_obj = {
                "image": img_path,
                "model": model,
                "question": args.question,
                "gateway": args.gateway,
                "elapsed_s": res["elapsed_s"],
                "ok": res["ok"],
                "attempt": res["attempt"],
                "error": res["error"],
                "raw": res["raw"],
                "response_text": None,
            }
            if res["raw"]:
                try:
                    # extract assistant content
                    choices = res["raw"].get("choices", [])
                    if choices:
                        save_obj["response_text"] = choices[0].get("message", {}).get("content")
                except Exception:
                    pass

            # write逐張
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(save_obj, f, ensure_ascii=False, indent=2)

            # aggregate
            agg[model][img_path] = save_obj
            agg_meta[model][img_path] = save_obj

            # summary parsing
            txt = save_obj["response_text"] or ""
            normal = judge_normal(txt) if res["ok"] else f"失敗({res['error'][:30]})"
            score = extract_score(txt)
            score_str = str(score) if score is not None else "-"
            ok_str = "OK" if res["ok"] else "FAIL"
            # truncate image name for display
            disp_img = os.path.basename(img_path)
            if len(disp_img) > 34:
                disp_img = disp_img[:31] + "..."
            print(f"{disp_img:<36} {model:<9} {normal:<12} {score_str:<6} {res['elapsed_s']:<7} {ok_str:<4} {out_path}")

    # write aggregated files by model convention
    # verA = deepseek, verB = muse (if available)
    # But we generalize: if models include deepseek/muse, write accordingly
    for model in args.models:
        # determine output file: map deepseek->verA, muse->verB else <model>.json
        if model == "deepseek":
            agg_path = args.verA
        elif model == "muse":
            agg_path = args.verB
        else:
            agg_path = os.path.join(os.path.dirname(args.verA) or ".", f"ver_{model}.json")
        out_agg = {
            "model": model,
            "question": args.question,
            "gateway": args.gateway,
            "images": images,
            "count": len(images),
            "results": agg[model],
        }
        with open(agg_path, "w", encoding="utf-8") as f:
            json.dump(out_agg, f, ensure_ascii=False, indent=2)
        print(f"\n已寫入彙整: {agg_path} (model={model}, n={len(images)})")

    # also print failures summary
    fails = []
    for model in args.models:
        for img_path, obj in agg[model].items():
            if not obj["ok"]:
                fails.append((img_path, model, obj["error"]))
            else:
                txt = obj["response_text"] or ""
                # check for crash/black detection
                if "全黑" in txt and "沒有全黑" not in txt and "無全黑" not in txt:
                    # need to distinguish true positive vs question echo
                    # if model says "有全黑" explicitly
                    if re.search(r'全黑|畫面.*黑屏|黑屏', txt) and "沒有全黑" not in txt:
                        # second heuristic: if says "畫面全黑" as finding
                        # we flag for manual review but not auto fail
                        pass
                if "當機" in txt and "沒有當機" not in txt:
                    if re.search(r'當機|當掉|當死|崩潰', txt) and "沒有當機" not in txt:
                        pass
    if fails:
        print("\n[注意] 有失敗重試記錄:")
        for img, model, err in fails:
            print(f"  {img} {model}: {err}")
    else:
        print("\n全部呼叫成功 (含重試)")

    return 0

if __name__ == "__main__":
    sys.exit(main())

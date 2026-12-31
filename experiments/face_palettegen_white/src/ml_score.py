#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ml_score.py -- 本地 gateway (deepseek/muse) 對『NES 轉後圖』做臉部可辨識度評分.

標準:眼/眉/嘴是否可辨識、膚色是否斑駁/白點、五官是否清楚。輸出 1-10。
逐張輸出 scores_raw/,彙整 ml_scores.json。
usage: ml_score.py [--models deepseek muse]
"""
import base64
import json
import os
import re
import sys
import time
import urllib.request

EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NES = os.path.join(EXP, 'nes')
RAW = os.path.join(EXP, 'scores_raw')
os.makedirs(RAW, exist_ok=True)
GATEWAY = 'http://127.0.0.1:21000/v1/chat/completions'
TIMEOUT = 240
MODELS = ['deepseek', 'muse']

QUESTION = (
    "這是一張 256x240 的 NES(FC)風格像素立繪。請只評估『臉部可辨識度』。\n"
    "評分標準(1-10分):眼睛、眉毛、嘴巴是否清晰可辨識;輪廓線是否連續;"
    "膚色是否均勻(不是斑駁、不是佈滿白色斑點/白雜點);五官是否糊掉。\n"
    "最高10分=五官清楚、膚色均勻;最低1分=五官糊掉或膚色佈滿白點。\n"
    "只輸出一個 JSON(不要多餘文字):"
    '{"face_score": <1-10整數>, "eyes": "clear|partial|broken", "mouth": "clear|partial|broken", '
    '"skin_even": true/false, "white_speckle": true/false, "reason": "<一句話>"}')


def b64(path):
    with open(path, 'rb') as f:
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
                return {"ok": True, "elapsed": round(time.time() - t0, 1), "text": txt}
        except Exception as e:
            if attempt == 1:
                time.sleep(2)
                continue
            return {"ok": False, "elapsed": round(time.time() - t0, 1), "text": None,
                    "error": f"{type(e).__name__}: {e}"}


def extract_json(txt):
    if not txt:
        return None
    m = re.search(r'\{.*\}', txt, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


models = MODELS
if '--models' in sys.argv:
    i = sys.argv.index('--models')
    models = sys.argv[i + 1:]

# 只評 NES 轉後(固定色盤)主圖,排除 _4x/_auto
files = sorted(f for f in os.listdir(NES)
               if f.endswith('.png') and not f.endswith('_4x.png')
               and not f.endswith('_auto.png'))
agg = {}
for fn in files:
    stem = fn[:-4]
    path = os.path.join(NES, fn)
    img_b64 = b64(path)
    agg[stem] = {}
    for model in models:
        r = call(model, img_b64, QUESTION)
        j = extract_json(r.get('text')) if r['ok'] else None
        obj = {"ok": r["ok"], "elapsed": r["elapsed"], "parsed": j,
               "raw": r.get("text"), "error": r.get("error")}
        with open(os.path.join(RAW, f"{stem}__{model}.json"), 'w', encoding='utf-8') as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)
        agg[stem][model] = obj
        sc = j.get('face_score') if j else None
        print('%-6s %-9s score=%s eyes=%s mouth=%s even=%s speckle=%s (%ss)' % (
            stem, model, sc, (j or {}).get('eyes'), (j or {}).get('mouth'),
            (j or {}).get('skin_even'), (j or {}).get('white_speckle'), r['elapsed']), flush=True)

json.dump(agg, open(os.path.join(EXP, 'ml_scores.json'), 'w'), ensure_ascii=False, indent=1)
print('WROTE ml_scores.json')

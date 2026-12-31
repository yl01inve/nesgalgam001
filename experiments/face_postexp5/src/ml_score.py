#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ml_score.py -- 本地 gateway (deepseek/muse) 對『臉部 4x 裁切』評分 (face_postexp5).

對象: 直轉 (nes_direct) 與 C 法 (nes_c) 的「臉框 4x 裁切」, 標準與上一批相同:
眼/眉/嘴是否可辨識、膚色是否均勻(非斑駁/白斑)、五官是否糊掉。1-10。
彙整 ml_scores.json (key = '<stem>__<kind>'), 原始回應存 scores_raw/。
usage: ml_score.py [--models deepseek muse] [--kinds nes_direct nes_c]
"""
import base64
import json
import os
import re
import sys
import time
import urllib.request

import numpy as np
from PIL import Image

EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(EXP, 'scores_raw')
FACES = os.path.join(EXP, 'faces')
os.makedirs(RAW, exist_ok=True)
os.makedirs(FACES, exist_ok=True)
GATEWAY = 'http://127.0.0.1:21000/v1/chat/completions'
TIMEOUT = 240
MODELS = ['deepseek', 'muse']
KINDS = ['nes_direct', 'nes_c']

QUESTION = (
    "這是一張 NES(FC)像素立繪的『臉部放大裁切』。請只評估臉部可辨識度。\n"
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


def face_crop(kind, stem):
    met = json.load(open(os.path.join(EXP, 'metrics.json')))
    x0, y0, x1, y1 = met[stem]['face_box']
    pad = 6
    im = Image.open(os.path.join(EXP, kind, stem + '.png')).convert('RGB')
    W, H = im.size
    cr = im.crop((max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)))
    cr = cr.resize((cr.width * 4, cr.height * 4), Image.NEAREST)
    p = os.path.join(FACES, f'{stem}__{kind}_face_4x.png')
    cr.save(p)
    return p


def main():
    models = MODELS
    kinds = KINDS
    if '--models' in sys.argv:
        i = sys.argv.index('--models')
        models = [a for a in sys.argv[i + 1:] if not a.startswith('--')]
    if '--kinds' in sys.argv:
        i = sys.argv.index('--kinds')
        kinds = [a for a in sys.argv[i + 1:] if not a.startswith('--')]
    met = json.load(open(os.path.join(EXP, 'metrics.json')))
    stems = sorted(met)
    agg = {}
    for kind in kinds:
        for stem in stems:
            key = f'{stem}__{kind}'
            face_crop(kind, stem)
            path = os.path.join(FACES, f'{stem}__{kind}_face_4x.png')
            img_b64 = b64(path)
            agg[key] = {}
            for model in models:
                r = call(model, img_b64, QUESTION)
                j = extract_json(r.get('text')) if r['ok'] else None
                obj = {"ok": r["ok"], "elapsed": r["elapsed"], "parsed": j,
                       "raw": r.get("text"), "error": r.get("error")}
                with open(os.path.join(RAW, f"{key}__{model}.json"), 'w', encoding='utf-8') as fh:
                    json.dump(obj, fh, ensure_ascii=False, indent=1)
                agg[key][model] = obj
                sc = j.get('face_score') if j else None
                print('%-18s %-9s score=%s eyes=%s mouth=%s even=%s speckle=%s (%ss)' % (
                    key, model, sc, (j or {}).get('eyes'), (j or {}).get('mouth'),
                    (j or {}).get('skin_even'), (j or {}).get('white_speckle'), r['elapsed']), flush=True)
    json.dump(agg, open(os.path.join(EXP, 'ml_scores.json'), 'w'), ensure_ascii=False, indent=1)
    print('WROTE ml_scores.json keys=%d' % len(agg))


if __name__ == '__main__':
    main()

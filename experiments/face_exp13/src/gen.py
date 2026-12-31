#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen.py -- 實驗13 生圖: FLUX.2-klein-4B (OV, CPU), 384x640, 4 steps, guidance 1.0.

usage: <ovx>/bin/python3 gen.py jobs.json <outdir>
jobs: name, prompt, seed, w, h, steps
"""
import json, os, sys, time
import torch
from optimum.intel import OVFlux2KleinPipeline

M = '/mnt/disk3/work/21434/temp/w/FCSF001_Claude/人工實驗/FLUX.2-klein-4B-ov'
jobs = json.load(open(sys.argv[1]))
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
t = time.time()
pipe = OVFlux2KleinPipeline.from_pretrained(M, compile=True, ov_config={
    'CACHE_DIR': '', 'INFERENCE_NUM_THREADS': 40})
print('loaded', round(time.time() - t), 's', flush=True)
for j in jobs:
    dst = os.path.join(out, j['name'] + '.png')
    if os.path.exists(dst):
        print('skip', j['name'], flush=True)
        continue
    t = time.time()
    img = pipe(prompt=j['prompt'], width=j['w'], height=j['h'],
               num_inference_steps=j.get('steps', 4), guidance_scale=1.0,
               generator=torch.Generator('cpu').manual_seed(j['seed'])).images[0]
    img.save(dst)
    print(j['name'], img.size, round(time.time() - t), 's', flush=True)

"""Local FLUX.2-klein-4B (OpenVINO) image generator.
usage: python3 flux_gen.py jobs.json outdir
job = {name, prompt, seed, w, h, steps?}
Distilled model -> steps=4, guidance_scale=1.0 (fixed seed for reproducibility).
"""
import json, os, sys, time, torch
from optimum.intel import OVFlux2KleinPipeline

MODEL = os.environ.get('FLUX_MODEL',
    '/mnt/disk3/work/21434/temp/w/FCSF001_Claude/人工實驗/FLUX.2-klein-4B-ov')


def main():
    jobs = json.load(open(sys.argv[1]))
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    t = time.time()
    pipe = OVFlux2KleinPipeline.from_pretrained(MODEL, compile=True, ov_config={
        'CACHE_DIR': os.environ.get('FLUX_CACHE', ''),
        'INFERENCE_NUM_THREADS': int(os.environ.get('FLUX_THREADS', '40'))})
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
    print('ALL DONE', flush=True)


if __name__ == '__main__':
    main()

import sys, os, glob, json, time
import numpy as np
from PIL import Image
sys.path.insert(0,'/root/nesgalgam001/tools'); sys.path.insert(0,'/root/.hermes/cache/scratch')
import nesimg
from nespal import RGB, tile8
import cmethod_adaptive as CA
ROOT='/root/nesgalgam001'; NESDIR=ROOT+'/art/nes'
files=sorted(glob.glob(ROOT+'/art/scenes/*.png'))
srcs=[np.asarray(Image.open(f).convert('RGB'),np.uint8) for f in files]
pal=[int(c) for c in nesimg.global_palette(srcs)]
json.dump(pal,open(NESDIR+'/palette.json','w'))
print('palette',pal,flush=True)
pal_rgb=RGB[np.array(pal)].reshape(4,4,3).astype(np.float64)
total=0;mx=0;t0=time.time()
for i,f in enumerate(files):
    name=os.path.splitext(os.path.basename(f))[0]
    im=np.asarray(Image.open(f).convert('RGB'),np.uint8)
    rec,pm,tex=CA.convert(im,pal,RGB,tex_thr=12.0)
    tiles=[];seen={};nt=np.zeros(960,np.uint16);pos=np.zeros(960,np.uint8)
    for ty in range(30):
        for tx in range(32):
            blk=rec[ty*8:ty*8+8,tx*8:tx*8+8].reshape(-1,3).astype(np.float64)
            p=pal_rgb[int(pm[ty,tx])]
            idx=((blk[:,None,:]-p[None])**2).sum(-1).argmin(1).astype(np.uint8).reshape(8,8)
            key=tile8(idx)
            if key not in seen: seen[key]=len(tiles);tiles.append(key)
            nt[ty*32+tx]=seen[key];pos[ty*32+tx]=int(pm[ty,tx])
    tarr=np.frombuffer(b''.join(tiles),np.uint8).reshape(-1,16).copy()
    np.savez(NESDIR+'/'+name+'.npz',tiles=tarr,nt=nt,pos_pal=pos,palette=np.array(pal,np.uint8),metrics=json.dumps({'unique_tiles':len(tiles)}),src=im)
    Image.fromarray(rec,'RGB').save(NESDIR+'/'+name+'_prev.png')
    Image.fromarray(rec,'RGB').resize((1024,960),Image.NEAREST).save(NESDIR+'/'+name+'_4x.png')
    total+=len(tiles);mx=max(mx,len(tiles))
    if (i+1)%60==0: print('  ...%d/%d avg=%.0f (%.0fs)'%(i+1,len(files),total/(i+1),time.time()-t0),flush=True)
print('DONE total=%d max=%d'%(total,mx))

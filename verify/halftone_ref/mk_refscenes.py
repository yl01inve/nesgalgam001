# compose representative scenes from art/raw (same logic as tools/compose.py)
import os, numpy as np
from PIL import Image, ImageDraw
from collections import deque

RAW="art/raw"; OUT="verify/halftone_ref/color"
os.makedirs(OUT, exist_ok=True)
DIALOG_BG=(16,16,48); BORDER=(200,200,220)

def open_rgb(p):
    im=Image.open(p); im.load(); return im.convert("RGB")

def remove_bg_to_alpha(pil, thresh=32):
    arr=np.array(pil.convert("RGB")); h,w,_=arr.shape
    alpha=np.full((h,w),255,np.uint8); bg=arr[0,0].astype(np.int16)
    vis=np.zeros((h,w),bool); q=deque(); t2=thresh*thresh
    def near(y,x):
        dr=int(arr[y,x,0])-int(bg[0]); dg=int(arr[y,x,1])-int(bg[1]); db=int(arr[y,x,2])-int(bg[2])
        return dr*dr+dg*dg+db*db < t2
    for x in range(w):
        for y in (0,h-1):
            if not vis[y,x] and near(y,x): q.append((y,x)); vis[y,x]=True
    for y in range(h):
        for x in (0,w-1):
            if not vis[y,x] and near(y,x): q.append((y,x)); vis[y,x]=True
    while q:
        y,x=q.popleft(); alpha[y,x]=0
        for dy,dx in ((1,0),(-1,0),(0,1),(0,-1)):
            ny,nx=y+dy,x+dx
            if 0<=ny<h and 0<=nx<w and not vis[ny,nx]:
                vis[ny,nx]=True
                if near(ny,nx): q.append((ny,nx))
    return Image.fromarray(np.dstack([arr,alpha]),"RGBA")

def compose(bg,ch,expr,pos):
    bg_im=open_rgb(f"{RAW}/bg_{bg}.png").resize((256,240),Image.LANCZOS)
    ch_im=open_rgb(f"{RAW}/ch_{ch}_{expr}.png")
    a0=np.array(ch_im); bgc=a0[0,0]; th=32 if int(bgc[0])+int(bgc[1])+int(bgc[2])>600 else 42
    ch_rgba=remove_bg_to_alpha(ch_im,thresh=th); al=np.array(ch_rgba.split()[-1])
    ys,xs=np.where(al>10)
    if len(ys):
        y0,y1,x0,x1=ys.min(),ys.max(),xs.min(),xs.max()
        cr=ch_rgba.crop((x0,y0,x1+1,y1+1)); cw,chh=cr.size
        nh=190; nw=int(round(cw*nh/chh))
        if nw>200: nw=200; nh=int(round(chh*nw/cw))
        cr=cr.resize((nw,nh),Image.LANCZOS)
        x=20 if pos=='l' else (256-nw-20 if pos=='r' else (256-nw)//2)
        base=bg_im.convert("RGBA"); base.alpha_composite(cr,dest=(x,190-nh)); bg_im=base.convert("RGB")
    d=ImageDraw.Draw(bg_im)
    d.rectangle([0,192,255,239],fill=DIALOG_BG); d.line([(0,191),(255,191)],fill=BORDER)
    d.rectangle([0,192,1,239],fill=BORDER); d.rectangle([254,192,255,239],fill=BORDER)
    d.line([(0,239),(255,239)],fill=BORDER)
    return bg_im

def compose_cg(key):
    im=open_rgb(f"{RAW}/cg_{key}.png").resize((256,240),Image.LANCZOS)
    d=ImageDraw.Draw(im)
    d.rectangle([0,192,255,239],fill=DIALOG_BG); d.line([(0,191),(255,191)],fill=BORDER)
    d.rectangle([0,192,1,239],fill=BORDER); d.rectangle([254,192,255,239],fill=BORDER)
    d.line([(0,239),(255,239)],fill=BORDER)
    return im

scenes=[("class","yizhen","smile","c"),("gate","yutong","smile","c"),
        ("library","xinyan","shy","c"),("gym","yuqing","smile","c"),
        ("music","xiaozhu","smile","c"),("yard","zhihan","smile","c")]
for bg,ch,ex,po in scenes:
    name=f"{bg}__{ch}_{ex}__{po}"
    compose(bg,ch,ex,po).save(f"{OUT}/{name}.png")
    print("composed",name)
for cg in ["festival","beach","sunset"]:
    compose_cg(cg).save(f"{OUT}/cg__{cg}.png"); print("composed cg__"+cg)

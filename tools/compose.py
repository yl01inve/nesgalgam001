#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NES 合成 256x240"""
import os, sys, glob, shutil
import numpy as np
from PIL import Image, ImageDraw
import importlib.util
from collections import deque

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RAW = os.path.join(ROOT, "art/raw")
SCENES = os.path.join(ROOT, "art/scenes")
GALLERY = os.path.join(ROOT, "art/gallery")
SCRIPT = os.path.join(ROOT, "tools/script_zh.py")
os.makedirs(SCENES, exist_ok=True)
os.makedirs(GALLERY, exist_ok=True)

spec = importlib.util.spec_from_file_location("script_zh", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

scene_keys=set()
cg_keys=set()
def collect(beats):
    for b in beats:
        if 'bg' in b and 'ch' in b:
            scene_keys.add((b['bg'], b['ch'], b.get('expr','smile'), b.get('pos','c')))
        if 'cg' in b:
            k=b['cg']
            if k.startswith("cg_"): k=k[3:]
            if k.startswith("cg__"): k=k[4:]
            cg_keys.add(k)
collect(mod.ALONE)
for v in mod.ROUTES.values(): collect(v)
for v in mod.ENDING.values(): collect(v)
print(f"場景 {len(scene_keys)} CG {cg_keys}")

DIALOG_BG=(16,16,48)
BORDER=(200,200,220)
# 立繪頭肩裁切比例: 只取立繪 bbox 上半此比例(含頭+肩), 讓臉變大約 1.5x。
HEAD_FRAC=0.62

BG_COLORS={'class':(210,200,180),'hall':(190,200,210),'library':(180,160,130),'gym':(200,210,180),'roof':(135,180,220),'yard':(120,170,120),'nurse':(240,240,220),'music':(210,180,180),'gate':(200,190,170),'shop':(220,200,160),'sakura':(255,200,210),'club':(190,180,150)}
def placeholder_bg(key,w=512,h=480):
    col=BG_COLORS.get(key,(180,180,180))
    im=Image.new("RGB",(w,h),col)
    draw=ImageDraw.Draw(im)
    draw.rectangle([0,h-80,w,h],fill=(int(col[0]*0.8),int(col[1]*0.8),int(col[2]*0.8)))
    if key in ('class','library','club'):
        for x in [40,180,320,440]:
            draw.rectangle([x,40,x+50,180],fill=(180,220,255),outline=(60,60,60),width=3)
    elif key=='gym':
        draw.ellipse([180,120,330,300],outline=(200,80,30),width=4)
        draw.rectangle([0,300,w,310],fill=(180,140,80))
    elif key=='roof':
        draw.rectangle([0,200,w,220],fill=(120,120,120))
        draw.rectangle([60,80,200,200],fill=(200,200,200),outline=(60,60,60),width=2)
    elif key=='sakura':
        for cx,cy in [(100,120),(250,80),(380,150),(150,200),(320,220)]:
            draw.ellipse([cx-30,cy-20,cx+30,cy+20],fill=(255,180,200))
    elif key=='yard':
        draw.ellipse([80,60,220,220],fill=(60,140,60))
        draw.rectangle([180,220,280,320],fill=(100,70,30))
    try: draw.text((10,10),key,fill=(30,30,30))
    except: pass
    return im

def placeholder_cg(key,w=512,h=480):
    col={'festival':(255,220,100),'sports':(120,200,120),'sunset':(255,140,80),'rain':(120,140,180),'beach':(80,180,220),'graduation':(220,180,220)}.get(key,(200,200,200))
    im=Image.new("RGB",(w,h),col)
    draw=ImageDraw.Draw(im)
    if key=='festival':
        for x in [80,200,320,400]:
            draw.rectangle([x,180,x+60,320],fill=(255,80,80),outline=(60,0,0),width=2)
            draw.polygon([(x,180),(x+30,140),(x+60,180)],fill=(255,200,0))
    elif key=='sports':
        draw.rectangle([0,280,w,380],fill=(180,60,40))
        draw.rectangle([0,200,w,280],fill=(120,180,100))
    elif key=='sunset':
        for y in range(h):
            t=y/h; draw.line([(0,y),(w,y)],fill=(int(255-t*60),int(120+t*60),int(80+t*80)))
        draw.ellipse([w-140,40,w-40,140],fill=(255,240,180))
    elif key=='rain':
        for y in range(h):
            t=y/h; draw.line([(0,y),(w,y)],fill=(int(120+t*40),int(140+t*40),int(180+t*30)))
        for i in range(80):
            x=(i*67)%w; y=(i*41)%h
            draw.line([(x,y),(x-6,y+12)],fill=(200,220,255))
        draw.ellipse([200,120,310,160],fill=(200,200,220)); draw.rectangle([250,160,260,320],fill=(180,180,190))
    elif key=='beach':
        draw.rectangle([0,0,w,180],fill=(120,200,255)); draw.ellipse([w-100,30,w-40,90],fill=(255,255,180))
        draw.rectangle([0,180,w,260],fill=(255,230,120)); draw.rectangle([0,260,w,h],fill=(80,150,220))
    elif key=='graduation':
        draw.rectangle([0,0,w,h],fill=(240,230,180))
        for x in [60,180,300,420]:
            draw.rectangle([x,80,x+40,320],fill=(80,80,120)); draw.polygon([(x,80),(x+20,40),(x+40,80)],fill=(220,80,80))
    try: draw.text((10,10),"CG:"+key,fill=(30,30,30))
    except: pass
    return im

def safe_open_rgb(path):
    try:
        im=Image.open(path); im.load(); return im.convert("RGB")
    except Exception as e:
        print(f"  warn open fail {path}: {e}"); return None

def remove_bg_to_alpha(pil_img, thresh=32):
    arr=np.array(pil_img.convert("RGB"))
    h,w,_=arr.shape
    alpha=np.full((h,w),255,dtype=np.uint8)
    bg_color=arr[0,0].astype(np.int16)
    visited=np.zeros((h,w),dtype=bool)
    q=deque()
    thresh_sq=thresh*thresh
    for x in range(w):
        for y in [0,h-1]:
            if not visited[y,x]:
                dr=int(arr[y,x,0])-int(bg_color[0]); dg=int(arr[y,x,1])-int(bg_color[1]); db=int(arr[y,x,2])-int(bg_color[2])
                if dr*dr+dg*dg+db*db < thresh_sq:
                    q.append((y,x)); visited[y,x]=True
    for y in range(h):
        for x in [0,w-1]:
            if not visited[y,x]:
                dr=int(arr[y,x,0])-int(bg_color[0]); dg=int(arr[y,x,1])-int(bg_color[1]); db=int(arr[y,x,2])-int(bg_color[2])
                if dr*dr+dg*dg+db*db < thresh_sq:
                    q.append((y,x)); visited[y,x]=True
    dirs=[(1,0),(-1,0),(0,1),(0,-1)]
    while q:
        y,x=q.popleft()
        alpha[y,x]=0
        for dy,dx in dirs:
            ny,nx=y+dy,x+dx
            if 0<=ny<h and 0<=nx<w and not visited[ny,nx]:
                visited[ny,nx]=True
                dr=int(arr[ny,nx,0])-int(bg_color[0]); dg=int(arr[ny,nx,1])-int(bg_color[1]); db=int(arr[ny,nx,2])-int(bg_color[2])
                if dr*dr+dg*dg+db*db < thresh_sq:
                    q.append((ny,nx))
    rgba=np.dstack([arr,alpha])
    return Image.fromarray(rgba,mode="RGBA")

def composite_one(bg_key,ch_key,expr,pos):
    bg_path=os.path.join(RAW,f"bg_{bg_key}.png")
    bg_im=safe_open_rgb(bg_path) if os.path.exists(bg_path) else None
    if bg_im is None:
        bg_im=placeholder_bg(bg_key,512,480)
    bg_small=bg_im.resize((256,240),Image.LANCZOS)
    # 立繪
    ch_path=os.path.join(RAW,f"ch_{ch_key}_{expr}.png")
    if not os.path.exists(ch_path):
        alt=os.path.join(RAW,f"ch_{ch_key}_smile.png")
        if os.path.exists(alt): ch_path=alt
        else:
            cands=glob.glob(os.path.join(RAW,"ch_*.png"))
            cands=[c for c in cands if "smoke" not in c]
            ch_path=cands[0] if cands else None
    ch_im = safe_open_rgb(ch_path) if ch_path and os.path.exists(ch_path) else None
    if ch_im is not None:
        arr0=np.array(ch_im); bgc=arr0[0,0]; bright=int(bgc[0])+int(bgc[1])+int(bgc[2]); thresh=32 if bright>600 else 42
        ch_rgba=remove_bg_to_alpha(ch_im,thresh=thresh)
        alpha=np.array(ch_rgba.split()[-1])
        coords=np.where(alpha>10)
        if len(coords[0])>0:
            y0,y1=coords[0].min(),coords[0].max(); x0,x1=coords[1].min(),coords[1].max()
            pad=2; y0=max(0,y0-pad); x0=max(0,x0-pad); y1=min(alpha.shape[0]-1,y1+pad); x1=min(alpha.shape[1]-1,x1+pad)
            cropped=ch_rgba.crop((x0,y0,x1+1,y1+1))
            cw,ch_h=cropped.size
            # --- 頭肩裁切 (head/shoulder crop): take the top ~0.62 of the
            #     portrait bbox so the face is ~1.5x bigger once placed.
            head_h=max(1,int(round(HEAD_FRAC*ch_h)))
            cropped=cropped.crop((0,0,cw,head_h))
            cw,ch_h=cropped.size
            # fit the head crop into the portrait area, height-first.
            new_h=190; new_w=int(round(cw*new_h/ch_h))
            max_w=232
            if new_w>max_w:
                new_w=max_w; new_h=int(round(ch_h*new_w/cw))
            cropped_small=cropped.resize((new_w,new_h),Image.LANCZOS)
            if pos=='l': x=0
            elif pos=='r': x=256-new_w
            else: x=(256-new_w)//2
            y=190-new_h
            bg_rgba=bg_small.convert("RGBA")
            bg_rgba.alpha_composite(cropped_small,dest=(x,y))
            bg_small=bg_rgba.convert("RGB")
    # 對話框
    draw=ImageDraw.Draw(bg_small)
    draw.rectangle([0,192,255,239],fill=DIALOG_BG)
    draw.line([(0,191),(255,191)],fill=BORDER,width=1)
    draw.rectangle([0,192,1,239],fill=BORDER); draw.rectangle([254,192,255,239],fill=BORDER)
    draw.line([(0,239),(255,239)],fill=BORDER,width=1)
    return bg_small

def composite_cg(cg_key):
    cg_path=os.path.join(RAW,f"cg_{cg_key}.png")
    im=safe_open_rgb(cg_path) if os.path.exists(cg_path) else None
    if im is None: im=placeholder_cg(cg_key,512,480)
    small=im.resize((256,240),Image.LANCZOS)
    draw=ImageDraw.Draw(small)
    draw.rectangle([0,192,255,239],fill=DIALOG_BG)
    draw.line([(0,191),(255,191)],fill=BORDER,width=1)
    draw.rectangle([0,192,1,239],fill=BORDER); draw.rectangle([254,192,255,239],fill=BORDER)
    draw.line([(0,239),(255,239)],fill=BORDER,width=1)
    return small

outputs=[]
for (bg,ch,expr,pos) in sorted(scene_keys):
    id_name=f"{bg}__{ch}_{expr}__{pos}"
    out_path=os.path.join(SCENES,id_name+".png")
    print(f"合成 {id_name}")
    img=composite_one(bg,ch,expr,pos)
    img.save(out_path)
    outputs.append(id_name)
for cg in sorted(cg_keys):
    id_name=f"cg__{cg}"
    out_path=os.path.join(SCENES,id_name+".png")
    print(f"合成CG {id_name}")
    img=composite_cg(cg)
    img.save(out_path)
    outputs.append(id_name)
# title
title_path=os.path.join(SCENES,"title.png")
try:
    if os.path.exists(os.path.join(RAW,"bg_sakura.png")):
        tb=safe_open_rgb(os.path.join(RAW,"bg_sakura.png"))
    elif os.path.exists(os.path.join(RAW,"bg_yard.png")):
        tb=safe_open_rgb(os.path.join(RAW,"bg_yard.png"))
    else: tb=None
    if tb is None: tb=placeholder_bg("sakura",512,480)
    tb_small=tb.resize((256,240),Image.LANCZOS)
    draw=ImageDraw.Draw(tb_small,"RGBA")
    draw.rectangle([0,80,256,140],fill=(16,16,48,180))
    tb_small.save(title_path)
    outputs.append("title")
    print("title done")
except Exception as e:
    print("title fail",e)
    Image.new("RGB",(256,240),(16,16,48)).save(title_path); outputs.append("title")
outputs_sorted=sorted(set(outputs))
with open(os.path.join(SCENES,"index.txt"),"w",encoding="utf-8") as f:
    for o in outputs_sorted: f.write(o+"\n")
    f.write("\n# gallery 共用 scenes，見 art/gallery/\n"); f.write(f"# total {len(outputs_sorted)} scenes\n")
for id_name in outputs_sorted:
    src=os.path.join(SCENES,id_name+".png"); dst=os.path.join(GALLERY,id_name+".png")
    if os.path.exists(src): shutil.copyfile(src,dst)
with open(os.path.join(GALLERY,"index.txt"),"w",encoding="utf-8") as f:
    for o in outputs_sorted: f.write(o+"\n")
    f.write("\n# gallery 與 scenes 共用同一批圖\n")
print(f"完成 {len(outputs_sorted)} 張")

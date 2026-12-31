from PIL import Image, ImageDraw
import glob, os
scenes = sorted(os.path.basename(p) for p in glob.glob('color/*.png'))
NES = '../../art/nes'
rowspec = [('color','① 來源合成圖(由 raw)', lambda s: f'color/{s}'),
           ('nes','② 目前 NES 彩色輸出', lambda s: f'{NES}/{s[:-4]}_prev.png'),
           ('h4','③ 漫畫網點 h4x4a', lambda s: f'h4/{s}'),
           ('h6','④ 漫畫網點 h6x6a', lambda s: f'h6/{s}'),
           ('h8','⑤ 漫畫網點 h8x8a', lambda s: f'h8/{s}')]
CW,CH,LBL,S = 256,240,26,2
W = CW*len(rowspec)*S; H = (CH*S+LBL)*len(scenes)+LBL
sheet = Image.new('RGB',(W,H),(18,18,28)); d = ImageDraw.Draw(sheet)
for c,(k,lab,_) in enumerate(rowspec):
    d.text((c*CW*S+8,7), lab, fill=(235,235,245))
y = LBL
for sc in scenes:
    d.text((8,y+7), sc, fill=(200,210,235))
    for c,(k,lab,fn) in enumerate(rowspec):
        p = fn(sc)
        if not os.path.exists(p):
            im = Image.new('RGB',(CW,CH),(80,0,0))
        else:
            im = Image.open(p).convert('RGB').resize((CW*S,CH*S), Image.NEAREST)
        sheet.paste(im,(c*CW*S, y+LBL))
    y += CH*S+LBL
sheet.save('halftone_sheet.png')
print('saved halftone_sheet.png', sheet.size)

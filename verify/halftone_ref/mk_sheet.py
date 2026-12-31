from PIL import Image, ImageDraw
import os
scenes = sorted(os.path.basename(p) for p in __import__('glob').glob('color/*.png'))
cols = [('color','來源合成圖'), ('h4','網點 h4x4a'), ('h6','網點 h6x6a'),
        ('h8','網點 h8x8a'), ('h8nl','h8x8a 不調對比')]
CW,CH,LBL,S = 256,240,24,2
W = CW*len(cols)*S; H = (CH*S+LBL)*len(scenes)+LBL
sheet = Image.new('RGB',(W,H),(18,18,28)); d = ImageDraw.Draw(sheet)
for c,(key,lab) in enumerate(cols):
    d.text((c*CW*S+6,6), lab, fill=(235,235,245))
y = LBL
for sc in scenes:
    d.rectangle([0,y-2,W,y+LBL-1],fill=(18,18,28))
    d.text((6,y+4), sc, fill=(200,210,235))
    for c,(key,lab) in enumerate(cols):
        im = Image.open(f'{key}/{sc}').convert('RGB').resize((CW*S,CH*S), Image.NEAREST)
        sheet.paste(im,(c*CW*S, y+LBL))
    y += CH*S+LBL
sheet.save('halftone_sheet.png')
print('saved halftone_sheet.png', sheet.size)

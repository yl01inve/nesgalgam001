from PIL import Image, ImageDraw
S='class__yizhen_smile__c.png'
opts=[('color',S,'來源'),('o2',S,'o2x2 最細(非網點)'),('o3',S,'o3x3'),('c5',S,'c5x5b 圓點'),
      ('h4',S,'h4x4a 最細網點'),('h6',S,'h6x6a'),('h8',S,'h8x8a'),('h16',S,'h16x16o 最粗')]
S2=2; ZX=4
CW,CH=256,240
# full row
def load(k):
    return Image.open(f'{k}/{S}').convert('RGB')
full=[load(k) for k,_,_ in opts]
crop_boxes=(96,40,176,120)  # 80x80 face area
crop=[im.crop(crop_boxes).resize(((crop_boxes[2]-crop_boxes[0])*ZX,(crop_boxes[3]-crop_boxes[1])*ZX),Image.NEAREST) for im in full]
LBL=26
W=CW*S2*len(opts); 
sheetH=LBL+CH*S2+LBL+80*ZX
sheet=Image.new('RGB',(W,sheetH),(18,18,28)); d=ImageDraw.Draw(sheet)
for i,(k,_,lab) in enumerate(opts):
    d.text((i*CW*S2+8,7),lab,fill=(235,235,245))
    sheet.paste(full[i].resize((CW*S2,CH*S2),Image.NEAREST),(i*CW*S2,LBL))
y2=LBL+CH*S2
d.text((8,y2+7),'↑ 放大 4x 看網點結構(臉部) →',fill=(200,210,235))
for i,(k,_,lab) in enumerate(opts):
    sheet.paste(crop[i],(i*CW*S2,y2+LBL))
sheet.save('finer_options_sheet.png')
print('saved finer_options_sheet.png',sheet.size)

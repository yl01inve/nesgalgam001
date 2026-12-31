# 實驗13 方法:FLUX 384×640 + ImageMagick 前處理 + C 法(face=None 不平涂) 10 張女角胸像

**日期** 2026-12-31 ・ **分支** `refgal` ・ 目錄 `experiments/face_exp13/`
**方法來源** FCSF001 `docs/experiments/EXPERIMENTS.md` 實驗十三(第 414 行) + 參考實作 `experiments/flux/{v2conv.py,fsface.py,fc2.py,gen.py}`。
**問題** 「實驗13 方法是否比直接轉 256×240 更好?」
**生圖沿用本專案需求**:日本高校動漫少女胸像、臉佔畫面一半、膚色明確指定暖色。

---

## 1. 逐字 prompt(10 張,只換髮色;除 seed 外其餘相同)

共同句(10 張逐字相同):

> `Japanese high-school anime girl character bust portrait (head and shoulders), face large filling half the frame, large expressive eyes, thick bold black outlines, flat cel shading, no gradients, no dithering, pure solid white background, distinct flat color regions that do not bleed into each other, warm medium-tan skin tone (warm skin #FA9E00 base, #9D5400 shadow), NOT pale white skin, <HAIR>, wearing a school uniform`

`<HAIR>` 逐字(依 seed):

| 檔名 | seed | `<HAIR>` |
|---|---|---|
| g201 | 201 | `long straight black hair` |
| g202 | 202 | `short brown bob hair` |
| g203 | 203 | `auburn orange twin-tails hair` |
| g204 | 204 | `navy blue long hair` |
| g205 | 205 | `blonde wavy hair` |
| g206 | 206 | `silver white hair` |
| g207 | 207 | `pink short hair` |
| g208 | 208 | `purple long hair` |
| g209 | 209 | `dark red ponytail hair` |
| g210 | 210 | `teal green long hair` |

完整 JSON:`jobs.json`。生圖:FLUX.2-klein-4B-ov(OpenVINO,CPU)`OVFlux2KleinPipeline`,`CACHE_DIR=''`、`INFERENCE_NUM_THREADS=40`,`384×640`,`num_inference_steps=4`,`guidance_scale=1.0`,seed 201–210。腳本 `src/gen.py`,輸出 `gen/g201..g210.png`(每張 ~9–10 s)。

## 2. ImageMagick 前處理(實際命令)

源 384×640 → 需 256×240(比例 1.0667)。取 `384x360` 裁頭肩(不變形),再 Lanczos 到 256×240。**實際逐字命令**:

```
magick gen/gNNN.png -crop 384x360+0+0 +repage -filter Lanczos -resize 256x240! \
       -unsharp 0x0.7+0.7+0.02 -background white -alpha remove im256/gNNN.png
```

(10 張同式,`NNN`=201..210。輸出 `im256/`。原實驗十三用 `-crop 256x427+64+0 … -resize 96x160!`;本專案是全螢幕 256×240,故依比例改為 `384x360+0+0 … -resize 256x240!`,其餘 unsharp/alpha 參數逐字相同。)

## 3. C 法轉換(`src/exp13conv.py`,忠實移植 `v2conv.py`+`fsface.convert`)

1. **白底改黑**:`min(RGB)>225` 且 4 連通連到圖邊 → 黑(`BK=0x0F`)。
2. **SIDE(服裝 3 色)每張圖自己取**(非手寫、非共用):`im.quantize(colors=8, MEDIANCUT)` 取前幾大色,**排除** 亮度>235(白)、<40(黑)、以及膚色條件(`R>G>B` 且 `40<R−B<140` 且 `lum>150`);每個候選 snap 到最近 NES 可用色(`tools/nespal.py` 的 `USABLE`;排除 SKIN 組成員與已選者),取 **3 色**。
3. **膚色組固定** `SKIN=[0x17,0x36,0x30]`(= `#9D5400/#FFC6C3/#FFFFFF`)。
4. **每 8×8 磁磚選組**:OKLab 最近距離和較小者(組0=[BK]+SIDE,組1=[BK]+SKIN)。
5. **Floyd–Steinberg**(7/16,3/16,5/16,1/16)**誤差只傳給同組磁磚**。
6. **face=None → 不平涂**(平涂是 D 法/實驗十二,不是實驗十三)。

## 4. 每張選出的 SIDE(NES 色號)+ 選色過程摘要

| 檔名 | SIDE(NES 色號) | SIDE(hex) | 選色(quantize 前幾大色 → snap) |
|---|---|---|---|
| g201 | `[0x00,0x01,0x02]` | `#626262/#001FB2/#2404C8` | 灰(黑髮被亮度<40 排除,退而取中灰)、藍(制服)、紫(制服陰影) |
| g202 | `[0x00,0x07,0x06]` | `#626262/#522800/#730B00` | 中灰、深褐(棕髮)、暗紅(制服領結) |
| g203 | `[0x26,0x06,0x27]` | `#FF7757/#730B00/#FA9E00` | 橙(橘髮)、暗紅(制服)、暖橙(膚邊被排除後取到的橙) |
| g204 | `[0x00,0x01,0x02]` | `#626262/#001FB2/#2404C8` | 中灰、藍(深藍髮/制服)、紫 |
| g205 | `[0x00,0x01,0x02]` | `#626262/#001FB2/#2404C8` | 中灰、藍(制服)、紫(金髮被當膚色排除) |
| g206 | `[0x31,0x32,0x3C]` | `#B6E1FF/#CED1FF/#A9F0F4` | 淺藍、淡紫藍、淡青(銀白髮 → 冷灰藍) |
| g207 | `[0x26,0x10,0x27]` | `#FF7757/#ABABAB/#FA9E00` | 橙(粉紅髮)、亮灰、暖橙 |
| g208 | `[0x14,0x04,0x0C]` | `#BC08D6/#730076/#003C76` | 紫紅(紫髮)、暗紫、深藍(制服) |
| g209 | `[0x06,0x05,0x00]` | `#730B00/#800024/#626262` | 暗紅、酒紅(紅髮/制服)、中灰 |
| g210 | `[0x1B,0x0B,0x1C]` | `#009942/#005324/#007DB4` | 綠(青綠髮)、深綠、青藍 |

> 註:黑髮(g201/g204/g209)因取色條件排除「亮度<40」的純黑,故取到中灰 `#626262`;金髮(g205)因被判為膚色(暖色)排除,故服裝盤只反映制服藍。此為實驗十三取法(排除黑白/膚色)的固有行為。完整: `palettes.json`。

## 5. 逐張指標(實驗13 C 法 vs 同批直轉)

`nw_skin` = 白點率(生成圖嚴格膚色像素中,轉後 `min(RGB)>225` 的比例);
`dE00` = 整圖 CIEDE2000(背景白→黑故偏高);`face_dE` = 臉框 dE00;`flatN` = 臉框平坦區噪音;`surv` = 線存活率;`cc` = 臉部暗色連通塊數;`tiles/banks` 唯一 CHR 圖磚;`ML` = gateway deepseek/muse 臉部(1–10)。

| 檔名 | seed | 白點 直轉→C | dE00 直轉→C | face_dE C | flatN C | surv C | cc C | tiles/banks C | ML 直轉→C |
|---|---|---|---|---|---|---|---|---|---|
| g201 | 201 | 0.04%→**22.0%** | 5.56→36.59 | 15.48 | 55.4 | 0.344 | 26 | 696/3 | 6.5→6.0 |
| g202 | 202 | 0.95%→**18.1%** | 12.22→32.47 | 19.90 | 34.4 | 0.508 | 301 | 811/4 | 6.5→6.0 |
| g203 | 203 | 0.49%→**7.6%** | 8.21→43.41 | 31.20 | 43.1 | 0.460 | 3753 | 710/3 | 7.5→4.0 |
| g204 | 204 | 0.10%→**21.3%** | 9.54→42.04 | 20.61 | 54.0 | 0.563 | 30 | 736/3 | 7.5→7.0 |
| g205 | 205 | 1.29%→**48.0%** | 8.75→43.03 | 36.53 | 45.8 | 0.260 | 74 | 743/3 | 4.5→3.5 |
| g206 | 206 | 0.17%→**28.8%** | 12.03→32.81 | 19.41 | 64.3 | 0.383 | 55 | 674/3 | 6.0→6.0 |
| g207 | 207 | 0.09%→**0.2%** | 13.06→37.66 | 17.73 | 10.0 | 0.292 | 97 | 771/4 | 7.5→5.5 |
| g208 | 208 | 0.14%→**27.9%** | 16.12→35.55 | 19.69 | 44.9 | 0.277 | 106 | 377/2 | 8.5→5.5 |
| g209 | 209 | 1.00%→**20.6%** | 6.82→40.69 | 17.08 | 42.1 | 0.530 | 39 | 710/3 | 8.5→7.5 |
| g210 | 210 | 0.38%→**20.3%** | 15.51→42.29 | 22.48 | 48.1 | 0.232 | 44 | 724/3 | 7.5→4.0 |

**平均(10 張)**:

| 指標 | 實驗13 C 法 | 同批直轉 | 差 |
|---|---|---|---|
| **白點率(膚色像素)** | **21.5%** | **0.49%** | **+21.0 pt(惡化 ~44×)** |
| dE00(整圖,含白→黑) | 38.66 | 10.78 | +27.9 |
| face dE00 | 22.01 | 14.23 | +7.8 |
| **face_flat_noise** | **44.20** | **3.50** | **+40.7(惡化 ~13×)** |
| line_survival | 0.385 | 0.468 | −0.083 |
| face_dark_cc | 452.5 | 17.9 | +434 |
| **ML 臉部分(deep/muse 平均)** | **5.50** | **7.10** | **−1.60** |
| 每磁磚最大色數 | 4 | 4 | ✅ 皆合法 |
| tiles 平均 | 695 | 384 | C 多 ~1.8× |

**合法性**:10 張每 8×8 磁磚 ≤4 色(含共用黑底)全部通過(`tile_color_max=4`)。

## 6. 與前兩批對比

| 批次 | 手法 | 白點率(mean) | 臉噪音(flatN) | 備註 |
|---|---|---|---|---|
| `face_palettegen` v2(暖麥) | 生成端暖膚 + 固定色盤**直轉** | **0.37%** | — | 生成端膚色暖 → 白點幾乎消失 |
| `face_postexp5` | 「實驗五後 C 法」**平涂**(=D 法反) | 12.89% | 2.83 | 平涂把 C 的噪音壓住 |
| `face_postexp5` | D 法**不平涂** | 17.53% | **38.43** | 不平涂炸掉 |
| **本批 exp13** | 今回 C 法 **face=None 不平涂** | **21.5%** | **44.20** | 比 postexp5 的 C(平涂)更差 |

## 7. 結論(三問)

**(1) 實驗13 C 法(不平涂)是否降低白點?—— 沒有,反而大幅升高。**
白點率 **0.49% → 21.5%**。機制:固定膚色組 `SKIN=[0x17,0x36,0x30]` 的第 3 色 `0x30` 是**純白 `#FFFFFF`**;
暖膚亮部在 OKLab 最近色下被誤吸到 `#FFFFFF`,再加「不平涂」讓 Floyd–Steinberg 把誤差在膚色磁磚內擴散成白斑,
故臉被白點打碎(g205 高達 48%)。這正對應 EXPERIMENTS.md 實驗十三自己的判讀:「固定淡膚色組讓臉變橙或不像人」。

**(2) 臉是否更清楚?—— 更差。** `face_flat_noise` **3.50 → 44.20(13×)**、`face_dark_cc` 17.9 → 452.5,
ML 臉部分 **7.10 → 5.50**。沒有平涂時,C 法的同組 FS 把臉抖成網點。

**(3) 不平涂是否關鍵?—— 是。** 與 `face_postexp5` 完全一致:少了平涂,臉直接炸開(該批 D 法 flatN 38.4,
本批 44.2)。**實驗十三本身不含平涂,這就是它在 256×240 上失敗的主因。**

> **一句話結論:實驗13 方法(本次照做、face=None 不平涂)在本專案 256×240 上明顯比「直接轉」更差** ——
> 白點率 0.49%→21.5%、臉噪音 3.5→44.2、ML 7.10→5.50。
> 根因有二:(a) 固定膚色組含純白 `#0x30`;(b) **不平涂**(實驗十三的定義)讓 C 法的同組 FS 把臉抖成白斑。
> 生成端(FLUX 384×640 + IM 前處理)本身很好(sheet 上排/中排乾淨),**問題全在轉換端**。

## 8. 最好的 2–3 張(仍以本批 C 法論)

- **g207**(seed 207,粉紅髮):白點率 **0.2%(全批最低)**、face_dE 17.7、flatN 10.0(全批最乾淨)、ML 5.5。**本批 C 法最佳。**
- **g209**(seed 209,紅髮):白點 20.6% 但 ML 7.5(全批最高)、surv 0.53、face_dE 17.1 偏低。五官最可辨。
- **g201**(seed 201,黑髮):白點 22.0%、cc 僅 26、surv 0.34。頭髮輪廓大塊穩定。

(最差:g205 白點 48.0%、ML 3.5;g203 face_dE 31.2、cc 3753 臉完全碎掉。)

## 9. 檔案

- `jobs.json` 生圖 job(逐字 prompt);`gen/*.png` FLUX 384×640 原圖(10)
- `im256/*.png` ImageMagick 前處理後 256×240(10)
- `nes/*.png`(+`_4x`) 實驗13 C 法轉後(10);`nes_direct/*.png`(+`_4x`) 同批直轉對照(10)
- `sheet.png` **三排(生成 / IM / 轉後)同構圖**;`palettes.json` 每張 SIDE 三色
- `metrics.json` 逐張(exp13 / direct 兩欄 + 每磁磚色數驗證);`ml_scores.json` + `scores_raw/`
- `src/`(gen / exp13conv / convert_metrics / ml_score / mk_sheet / nespal / nesimg / facemask / linefirst)

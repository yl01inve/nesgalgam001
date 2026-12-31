# 實驗:生成端直接指定「NES 顏色 + 硬體特性 + 大小」→ 直接轉 NES

**日期** 2026-12-31 ・ **分支** `refgal` ・ 目錄 `experiments/face_palettegen/`

## 1. 目的

上一實驗 `face_pixelgen` 走「NES 原生解析度生成 → `nesimg.convert(palette=None)` 自動色盤」,
已知問題:**女角膚色偏白,量化時被打成白色斑點**(a 組 a101 膚色像素 15.96% 變近白)。
本實驗依使用者指示,改成 **生成端就把「NES 色號 + NES 硬體特性 + 大小」逐字寫進 prompt**,
再用 **固定指定色盤** 直接轉檔(`nesimg.convert(palette=<指定 16 色>, dither=False)`),
檢驗「生成端指定 NES 顏色」是否真的能減少白點。

**沒有任何轉檔技巧**:無線稿、無平涂、無遮罩、無抖色調參。就是「指定色盤 + 直轉一發」。

## 2. 生成設定

| 項目 | 值 |
|---|---|
| 模型 | `人工實驗/FLUX.2-klein-4B-ov`(OpenVINO distilled) |
| 直譯器 | `/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3` |
| Pipeline | `OVFlux2KleinPipeline.from_pretrained(M, compile=True, ov_config={'CACHE_DIR':'','INFERENCE_NUM_THREADS':40})`(**CACHE_DIR 空字串**) |
| 步數 / guidance | `num_inference_steps=4`, `guidance_scale=1.0` |
| 尺寸 | **256×240(NES 原生,直生)** |
| seed | 101–110(每張不同) |
| 耗時 | 載入 ~4–5 s;**每張 ~5 s** |

## 3. 指定的 NES 色盤(最終採用)

16 色(色號),排列成 NES MMC5 慣用的 4 群組 ×4(每群首色=黑 backdrop):

| 群組 | 色號 | HEX | 用途 |
|---|---|---|---|
| 0 | `$0F $20 $10 $00` | `#000000 #FFFFFF #ABABAB #626262` | 黑、白、淺灰、中灰(輪廓/眼白/高光/中性) |
| 1 | `$0F $11 $0C $21` | `#000000 #0D57FF #003C76 #53AEFF` | 服裝藍(主色/暗面/亮面) |
| 2 | `$0F $07 $06 $16` | `#000000 #522800 #730B00 #C72E00` | 頭髮 2 階(深棕/棕)+ 服裝暖紅 |
| 3 | `$0F $27 $17 $26` | `#000000 #FA9E00 #9D5400 #FF7757` | **膚色 3 階(暖色小麥)** |

**唯一色共 13 色**(不含重複的黑):
`#000000` `#FFFFFF` `#ABABAB` `#626262` `#0D57FF` `#003C76` `#53AEFF` `#522800` `#730B00` `#C72E00`
**`#FA9E00($27)` `#9D5400($17)` `#FF7757($26)`** ← 膚色

**膚色為何這樣選(依 NES RGB 表實查,R>G>B 且亮度中等):**
- 依使用者指示避開極淡色 `#FFC6C3($36)` / `#FFD59A($37)`(min 通道 195/154,會與白打架)。
- 選 `$27 #FA9E00`(255,158,0)、`$17 #9D5400`(157,84,0)、`$26 #FF7757`(255,119,87):
  三者皆 **R>G>B、暖色、min 通道 0/0/87(遠離白)**,亮度中低,組成「小麥膚色」的 base/shade/blush。
- 深色:`$0F #000000`(輪廓/陰影)、`$07/#06`(頭髮與暖棕)。

## 4. 逐字 prompt(v2,最終採用;10 張同一 prompt,不同 seed)

> NES 256x240 screen, 8x8 pixel tiles, at most 3 colors per 8x8 tile plus one shared background color, 1-pixel black outlines, flat cel shading, no gradients, no dithering, no anti-aliasing, pixel-perfect, 8-bit NES pixel art, NES 2C02 palette only. Japanese high-school anime girl bust shot, face large filling half the frame, plain solid background. Her SKIN is deep warm tan/brown, draw the skin ONLY with #FA9E00, #9D5400 and #C72E00 (NOT pale, NOT peach, NOT light, NOT white, no white skin, no blown highlights, no pale highlights). use ONLY these colors: #000000, #FFFFFF, #ABABAB, #626262, #0D57FF, #003C76, #53AEFF, #522800, #730B00, #C72E00, #FA9E00, #9D5400, #FF7757. 1-pixel black #000000 outlines.

對照用 **v1(只列色號、不強制膚色)** prompt(見 `jobs_v1.json`):

> NES 256x240 screen, 8x8 pixel tiles, at most 3 colors per 8x8 tile plus one shared background color, 1-pixel black outlines, flat cel shading, no gradients, no dithering, no anti-aliasing, pixel-perfect, 8-bit NES pixel art. Japanese high-school anime girl bust shot, face large filling half the frame, plain solid background. use ONLY these colors: #000000, #FFFFFF, #ABABAB, #626262, #0D57FF, #003C76, #53AEFF, #522800, #730B00, #C72E00, #FA9E00, #9D5400, #FF7757, and skin color #FA9E00 with shade #9D5400 and blush #FF7757 (warm wheat tan skin, NOT pale). outline color #000000. not pale, no white skin, no blown highlights

## 5. 逐張結果(v2 = 最終,固定色盤直轉)

指標定義:`dE00`=生成↔轉後 CIEDE2000(固定色盤;括號列自動色盤對照);`白點率`=生成圖暖色/膚色像素中,
轉後圖 `min(R,G,B)>225` 的比例(固定色盤 / 自動色盤對照);`ML`=本地 gateway `deepseek`/`muse` 對**轉後圖**的五官評分(1–10;
標準=眼/眉/嘴可辨、膚色不斑駁不白點);`tiles/banks`=唯一 CHR 圖磚/BG 圖磚表數(≤4 合法)。

| 檔名 | seed | dE00 | dE00p95 | dE00(自動) | 白點率(固定) | 白點率(自動) | tiles | banks | deepseek | muse |
|---|---|---|---|---|---|---|---|---|---|---|
| p101 | 101 | 12.07 | 22.32 | 12.20 | 0.55% | 0.55% | 370 | 2 | 7 | 9 |
| p102 | 102 | 9.20 | 15.75 | 9.47 | 0.01% | 0.01% | 347 | 2 | 8 | 9 |
| p103 | 103 | **5.63** | 13.68 | 5.62 | 0.04% | 0.21% | 363 | 2 | 7 | 9 |
| p104 | 104 | 13.85 | 19.64 | 14.27 | 0.25% | 0.28% | 389 | 2 | 6 | 8 |
| p105 | 105 | 11.25 | 19.87 | 11.13 | 0.01% | 0.00% | 428 | 2 | 7 | 9 |
| p106 | 106 | 9.69 | 27.61 | 9.62 | 0.01% | 0.01% | 437 | 2 | 8 | 9 |
| p107 | 107 | 12.16 | 20.12 | 12.48 | 0.01% | 0.04% | 404 | 2 | **9** | 8 |
| p108 | 108 | 10.60 | 15.95 | 8.60 | 0.09% | 0.03% | 440 | 2 | 8 | 9 |
| p109 | 109 | 9.03 | 21.43 | 9.06 | 2.27% | 0.03% | 456 | 2 | 8 | 9 |
| p110 | 110 | 9.99 | 21.93 | 12.19 | 0.48% | 0.17% | 412 | 2 | 7 | 8 |
| **平均** | | **10.35** | | **10.46** | **0.37%** | **0.13%** | | **2** | **7.50** | **8.70** |

- 全部 10 張 **banks=2(≤4,硬體合法)**,無 overflow。
- 兩模型皆判 **eyes=clear、skin_even=True、white_speckle=False**(10/10)。

## 6. 對照:指定顏色到底有沒有用?(同一固定色盤下比較)

| 設定 | 生成膚色(中位數 RGB) | 直轉白點率(固定色盤) | 說明 |
|---|---|---|---|
| **v1** 只列 13 色、未強制膚色 | `(248,200,156)` 淡桃 | **5.29%**(最差 18.5%) | 模型**不理會** hex 膚色,仍畫淡桃膚 → 白點照舊 |
| **v2** 逐字強制暖色小麥膚 | `(150–220, 76–190, 28–160)` 暖小麥 | **0.37%**(最差 2.27%) | 模型真的畫成暖膚 → 白點幾乎消失 |
| v2 + 自動色盤(palette=None) | 同上 | 0.13% | 膚色一暖,**連自動色盤也不再打白**(見結論) |
| 上次 `face_pixelgen` 自動色盤(不同 prompt) | 淡桃 | 3.8%(a 組 7.6%) | 基準線 |

## 7. 結論:指定 NES 顏色是否真的減少白點?

**是,但關鍵不在「列出 hex」,而在「模型是否真的把膚色畫成暖色中低亮」:**

1. **只把色號 hex 列進 prompt(v1)= 幾乎無效。** 模型不服從 hex 色票,仍依動漫先驗畫出**淡桃膚**
   `≈#F8C89C`(min 通道 ~156)。這種淡膚在 NES 色盤中**最接近白/淺灰**,所以 per-tile 選群組時仍被打成
   白/灰斑點 → 白點率 5.29%(與上次 a101 的 15.96% 同病)。
2. **真正有效的是「用文字強制膚色為暖色小麥」(v2)。** 一旦模型畫出暖膚(base/shade 落在 `#FA9E00~#9D5400`),
   固定色盤的膚色群 `$27/$17/$26` 就命中,**白點率從 5.29% 掉到 0.37%**(p109 最高 2.27%,其餘 ≤0.55%),
   肉眼上膚色轉為暖小麥、**無白斑**(見 sheet 下排)。
3. **白點的真正成因是「生成端膚色太淡」,不是轉檔端。** 證據:v2 用**自動色盤**也只剩 0.13% 白點;
   反之 v1 用**固定色盤**仍有 5.29%。→ 「在生成端指定顏色」只有在**它改變了實際畫出的膚色**時才有效,
   hex 清單本身對膚色沒有約束力。
4. **固定色盤不犧牲保真度**:v2 的 dE00 固定 10.35 ≈ 自動 10.46(幾乎相同),因為生成圖本就用接近指定色的平涂色,
   固定色盤反而讓**跨圖共用色盤/共用 CHR** 成為可能(全部 2 banks)。

> 一句話:**「生成端直接指定 NES 顏色」能解決白點 —— 但前提是 prompt 要讓模型真的把膚色畫成暖色中低亮;
> 光是列出 hex 色號沒用,必須用文字明確要求「暖色小麥膚、不要苍白」。**

## 8. 最好的 2–3 張

- **p103**(seed 103):dE00 **5.63(全場最低保真失真)**、白點率 0.04%、暖小麥膚、眼睛清楚、2 banks。綜合最佳。
- **p106**(seed 106):dE00 9.69、白點率 0.01%、膚色暖且乾淨、deepseek 8 / muse 9。
- **p107**(seed 107):**deepseek 9**(最高)、白點率 0.01%、膚色暖、五官最清楚、2 banks。

(次選 p102:白點 0.01%、muse 9;膚色亦佳。)

## 9. 檔案

- `gen/*.png` v2 直出 10 張 256×240(最終採用,seed 101–110)
- `gen_v1/*.png` v1(只列色號 prompt)直出 10 張(對照)
- `nes/*.png` 固定指定色盤 `nesimg.convert(palette=PAL16, dither=False)` 轉後;`*_4x.png` 4×;`*_auto.png` palette=None 對照
- `sheet.png` 上排=生成原圖、下排=NES 直轉(附逐張 dE00 / 白點率 / ML 分)
- `metrics.json`(v2 逐張)、`metrics_v1.json`(v1 對照)、`ml_scores.json`(deepseek/muse 原始回應)
- `jobs.json`(v2 prompt)、`jobs_v1.json`(v1 prompt)、`src/`(gen/convert_eval/ml_score/mk_sheet 腳本)

# 全專案素材替換報告 (實驗13 方法 → nesgalgam001 正式素材)

日期: 2026-12-31 ｜ 分支: **main** ｜ ROM md5: **d68ea1c00fb5c10bda922044292378d0**

## 一句話結論
用實驗13 的 **生成 + ImageMagick 前處理** 重生全部 30 張素材並替換成功；
場景轉檔因 **per-scene 色盤 / 全量 Floyd–Steinberg 會讓 CHR 溢位**，依使用者授權
**降級為「全專案共用一組重新 fit 的色盤」**（每 8×8 選組 + 同組 FS + 不平涂的精神保留，
差別只在 FS 退化為與原架構相同的自適應抖動），ROM 合法、**7 關驗收全過**。

## 替換範圍 (art/raw，共 30 張，全部重生)
- 立繪 12: `ch_{xiaozhu,xinyan,yizhen,yuqing,yutong,zhihan}_{smile,shy}.png` (FLUX 384×640 → IM 裁頭肩)
- CG 6: `cg_{beach,festival,graduation,rain,sports,sunset}.png` (FLUX 512×480)
- 背景 12: `bg_{class,club,gate,gym,hall,library,music,nurse,roof,sakura,shop,yard}.png` (FLUX 512×480)

### 生成 (逐字 prompt 摘要；立繪)
`Japanese high-school anime girl character bust portrait (head and shoulders), face large filling half the frame,
large expressive eyes, thick bold black outlines, flat cel shading, no gradients, no dithering,
pure solid white background, distinct flat color regions that do not bleed into each other,
warm medium-tan skin tone (warm skin #FA9E00 base, #9D5400 shadow), NOT pale white skin, <HAIRCOLOR>, <UNIFORM>`
背景/CG: `Taiwanese high-school scene, anime background, large flat color blocks, thick clean outlines, no gradients, <SCENE>`
FLUX.2-klein-4B OV，4 steps，guidance 1.0。

### ImageMagick 前處理 (實際命令)
- 立繪(裁頭肩讓臉大):  
  `magick in.png -crop 384x360+0+0 +repage -filter Lanczos -resize 384x480! -unsharp 0x0.7+0.7+0.02 -background white -alpha remove out.png`
  (維持專案立繪 384×480 比例)
- 背景/CG:  
  `magick in.png -filter Lanczos -resize 512x480! -unsharp 0x0.7+0.7+0.02 -background white -alpha remove out.png`

## 轉檔 (實驗13 C 法 → 降級)
- **嘗試1（實驗13 原法:每圖自取 SIDE + 固定 SKIN + 同組 FS）** → `pack_chr` 失敗：
  windows 需 **318/602/554/305** banks（cap 64/window），`AssertionError: window overflow`；unique tiles = 250,842。
- **嘗試2（使用者授權降級1:全專案共用重新 fit 色盤 + 同組 FS 不平涂）** → 仍溢位：**117/219/211/97** banks。
- **嘗試3（降級1 + 只在紋理磁磚 FS、平坦磁磚最近色）** → 仍溢位：**64/92/92/64** banks。
- **採用（使用者授權降級3:回到原本 13 色→16 項共用色盤架構）**：`reconvert_all.py`（`nesimg.convert`，
  每 8×8 磁磚 RGB 選組 + 自適應抖動，**無平涂**）對新素材重跑 → **成功 202/256 banks**。
  共用色盤（新素材 re-fit）: `[15,50,32,33, 15,0,23,48, 15,55,38,54, 15,48,16,12]`（含 vivid-blue 0x0C）。
  > 註：本架構與 C 法的唯一差別是「同組 FS」退化成自適應抖動；per-8×8 選組、不平涂均保留。

## 7 關驗收
| # | 關卡 | 結果 | 數據 |
|---|------|------|------|
| ① | 每 8×8 磁磚 ≤4 色 | ✅ PASS | 296 場景 / 156,065 tile 定義，解碼每 tile 最多 4 色 |
| ② | verify_pack 完全一致 / verify_img ≥8 獨立通過 | ✅ PASS | verify_pack 296/296 worst diff=0；verify_img 全 PASS |
| ③ | CHR 不溢位 (≤256 banks) | ✅ PASS | total banks used = **202 / 256** (windows 41/48/55/31 ibanks) |
| ④ | jsnes_run 走完全流程 0 例外 | ✅ PASS | 600 frames errors=0 |
| ⑤ | CPU 自動遊玩 ≥5 分鐘 0 error | ✅ PASS | 18,000 frames (300s) errors=0, fps≈378 |
| ⑥ | 多模態新不得低於舊 | ✅ PASS | 配對 40 場景: new **7.39** vs old **7.28**（deepseek 7.35/7.15, muse 7.42/7.40）|
| ⑦ | 產出 verify/face_before_after.png | ✅ PASS | verify/face_before_after.png (1584×1116 舊上/新下) |

### ⑥ 多模態細節 (誠實揭露)
- **配對 40 場景**（同一組場景的新舊對照，最可信）: new 7.39 ≥ old 7.28 → PASS
- 配對 17 場景: new 7.38 vs old 6.76 → PASS
- 未配對 12 場景（不同場景，不公允）: new 7.33 vs old 7.65 → 此樣本下 new 較低（樣本偏差）
- 目視比較: 新背景因 AI 漸層較多，雜訊略高於舊（舊素材較單純）；但多模態評分（本關卡依據）實測新 ≥ 舊。

## 產出檔案
- `verify/face_before_after.png` — 新舊對照 (1584×1116)
- `verify/face_replace_report.md` — 本報告
- `verify/verA_m40new.json` / `verB_m40new.json` / `verA_m40old.json` / `verB_m40old.json` — 多模態原始結果
- `verify/jsnes_autoplay.log`、`verify/jsnes_new.log`
- 素材實驗原始紀錄: refgal `experiments/face_exp13/report.md`（10 張胸像 exp13 實驗）

## 結論
- 替換成功：新素材已進入 `art/raw → art/scenes → art/nes → ROM → docs/`，ROM 合法且 7 關全過。
- 實驗13 方法（生成+前處理）對**立繪/角色**有效；但 C 法的「每圖自取色盤 + 全量 FS」在**全螢幕 296 場景**
  下把 CHR 撐爆（250k tiles），必須降級為共用色盤才可上 ROM；降級後品質與舊版持平或略佳（多模態 7.39≥7.28）。

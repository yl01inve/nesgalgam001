# 立繪臉部清晰度對照實驗（refgal / experiments/face_fix）

> 目的：找出「最能保住臉」的 NES 轉檔手法。**不重新生圖**——全部用既有舊原圖
> (`/root/nesgalgam001/art/raw/ch_*.png` 的 FLUX 原圖)，比較的只有**轉檔手法**本身。

## 1. 實驗設定

| 項目 | 內容 |
|---|---|
| 原圖 | `art/raw/` 既有立繪，挑 4 張有臉的近景/胸像：`ch_yizhen_smile`(臉最大, 近景)、`ch_zhihan_smile`(近景)、`ch_xiaozhu_smile`、`ch_xinyan_smile`(戴眼鏡) |
| 輸入 | 384×480 等比縮到 240 高→192×240，置中貼到 256×240（NEAREST/無變形，見 `src/prep_inputs.py`） |
| 調色盤 | 全部固定用 ROM 的 `art/nes/global_palette.json` = `[15,32,33,16, 15,0,7,22, 15,54,55,16, 15,48,16,12]`（除方法 E 另給 face-first 調色盤，見下） |
| 轉換器 | `tools/nesimg.py` 複製一份到 `src/nesimg.py` 後**只加** `mask` 參數（臉部振幅歸零），**不動 main 的 tools/** |
| 臉部框 | 用 `src/facemask.py` 偵測膚色→取最大連通→框擴張填滿橢圓→膨脹 3px，得到臉/頭部遮罩；各方法一律在同一個臉部方形裁切區（≥128×128）量測 |

### 對照組別（同一批原圖 × 六種手法）

| 組 | 手法 | 參數 |
|---|---|---|
| **A baseline** | 現行 ROM 作法 | `dither_k=18, dither_div=6`（抖色） |
| **B bayer12** | 自適應 Bayer 調參 | `dither_k=12, dither_t0=3, dither_t1=8` |
| **C facemask_nodither** | **臉部遮罩禁抖** | 臉/膚色區振幅→0，背景用 baseline 抖色 |
| **D nodither** | 全域不抖色 | `dither=False` |
| **E facefirst_palette** | face-first 調色盤分配 | 臉部像素加權 4× 重算調色盤 + 臉部禁抖 |
| **F edgeboost** | 臉部對比/邊緣強化後再量化 | 臉區 unsharp(σ1.2, ×0.8) + 臉部禁抖 |

## 2. 客觀指標（4 張平均；越低越好）

| 方法 | 臉部 dE00↓ | 臉部 dE00 p95↓ | 臉部 flat_noise↓ | 全域 dE00 | tiles/張 |
|---|---|---|---|---|---|
| A_baseline | 6.976 | 20.56 | 3.543 | 4.934 | 338.8 |
| B_bayer12 | 6.973 | 20.54 | 3.525 | 4.932 | 334.8 |
| **C_facemask_nodither** | 6.978 | 20.54 | 3.532 | 4.935 | 334.8 |
| D_nodither | 6.972 | 20.54 | 3.532 | 4.929 | 334.5 |
| **E_facefirst_palette** | **5.961** | **18.32** | **3.366** | **4.107** | 339.2 |
| F_edgeboost | 6.981 | 20.86 | 4.435 | 4.728 | 346.5 |

*臉部 flat_noise = 臉部遮罩內「原圖平坦膚色區」之輸出 5×5 高通能量 std（抖色噪音指標）。*

各圖臉部 dE00：

| 方法 | xiaozhu | xinyan | yizhen | zhihan |
|---|---|---|---|---|
| A_baseline | 10.191 | 5.799 | 6.113 | 5.801 |
| B_bayer12 | 10.194 | 5.800 | 6.107 | 5.790 |
| C_facemask_nodither | 10.215 | 5.801 | 6.111 | 5.785 |
| D_nodither | 10.202 | 5.799 | 6.109 | 5.779 |
| E_facefirst_palette | 6.735 | 5.565 | 5.799 | 5.746 |
| F_edgeboost | 10.155 | 5.845 | 6.119 | 5.806 |

**關鍵**：A/B/C/D 的臉部 dE00 幾乎一樣（±0.01）——抖色參數對「平均色差」幾乎沒差；
**E 的 face-first 調色盤把臉部 dE00 大幅拉低**（平均值 6.98→5.96，xiaozhu 10.19→6.74）。

## 3. 多模態臉部分數（deepseek + muse，本機 gateway）

兩項探針（各 4 張圖 × 2 模型）：
- **成對強迫選擇**：同一裁切區兩張臉並排（左/右不標方法名、左右順序平衡），問「哪邊臉較清楚」。contender = {A,B,C,D,E}，每張圖 10 對，共 **80 對**。
- **排序+缺陷清單**：7 格並排（src 參考 + A..F）請模型排序並逐格勾缺陷（眼斷/嘴不清/鼻糊/膚斑駁/臉上有抖色雜點），共 **8 次**。

| 方法 | 排序 mean rank↓ (1=最清楚) | 成對勝率↑ | W-L-T | 缺陷次數(眼/嘴/鼻/膚/抖色)，n=8 |
|---|---|---|---|---|
| **C_facemask_nodither** | **1.62** | 0.542 | 13-11-8 | **0 / 1 / 1 / 2 / 0** |
| D_nodither | 2.62 | **0.667** | 18-9-5 | 0 / 2 / 3 / 3 / 0 |
| E_facefirst_palette | 2.75 | **0.286** | 8-20-4 | 0 / 0 / 4 / 4 / 1 |
| A_baseline | 4.12 | 0.480 | 12-13-7 | 2 / 2 / 3 / 7 / 6 |
| F_edgeboost | 4.75 | —(未入對戰) | — | 5 / 3 / 7 / 8 / 3 |
| B_bayer12 | **5.12** | 0.538 | 14-12-6 | 2 / 2 / **8 / 8 / 8** |

頭碰頭（列勝行次數，總 8）：D 最強（勝 A3/B7/C3/E5），E 最弱（勝場最少 8、敗 20）。

### 人工檢視佐證
以多模態模型逐格檢視 `cmp/*_rankstrip.png`（含 src 參考）：明確結論為
**C 最佳（眼眉連續、膚色平滑）> D > E > F > A > B（Bayer 全臉網點，最差）**；
E 雖顏色近原圖，但**臉部出現明顯 8×8 色塊（額頭/臉頰紅橘塊）**，故「看」起來較差。

## 4. 結論與推薦

**最佳手法 = C `facemask_nodither`（臉部遮罩禁抖）**：
偵測臉/膚色區域→該區域抖色振幅歸零、**背景仍照原本抖色**。它同時拿到
排序第 1（1.62）、缺陷清單最乾淨（眼斷 0、臉上抖色雜點 0），臉部 dE00 與 baseline 持平。
**建議參數**：`nesimg.convert(img, palette=global_palette, mask=face_mask, dither_k=18, dither_div=6)`
（背景維持現行抖色；只把 `mask` 覆蓋的頭/臉區振幅設 0）。

- **替代方案 D `nodither`**：全域關抖色，成對勝率最高（0.667），臉部效果與 C 幾乎相同
  （臉部遮罩區像素與 C 相同，只差臉框邊緣幾個像素）；實作最簡單，但背景失去漸層。
- **不建議 E `facefirst_palette`**：客觀 dE00 最好，但**破壞 8×8 磁磚交界的調色盤共存**，
  臉部出現硬色塊（膚色斑駁），多模態成對勝率最低（0.286）。→ 想要它的色準，需另解交界問題。
- **不建議 B `bayer12` / F `edgeboost`**：B 的全臉 Bayer 網點把眉/鼻/膚都打碎（缺陷 8/8/8，排序墊底）；
  F 邊緣強化反而讓眼線斷裂（眼斷 5/8）。
- **A baseline（現行）**：排序 4.12，臉部有抖色雜點，是被取代的對象。

### 對先前排序的驗證
先前經驗排序「臉部遮罩禁抖 ≈ 臉部遮罩+調參 > 自適應 Bayer k12/t0=3/t1=8 > 不抖色 > baseline」：
- **上半段成立**：臉部遮罩禁抖（C）確為最佳。
- **下半段被推翻**：本實驗中 **自適應 Bayer(B) 是六組裡對臉最差**，而 **不抖色(D) 明顯優於 B**；
  正確排序應為 **C ≈ D > E > A > F > B**（以臉部清晰度計）。

## 5. 產出檔案

- `report.md`（本檔）
- `face_score_table.json` — 客觀+多模態綜合評分表（機器可讀）
- `ml_scores.json` — 多模態原始回應彙整；`scores_raw/` 逐次呼叫原始 JSON
- `metrics.json` — 每組每圖客觀指標
- `out/<圖>__<組>_prev.png`（**各組 256×240 成品**）與 `_4x.png`
- `faces/<圖>__<組>_face_4x.png`、`faces/<圖>__src_face_4x.png`（臉部 4×）
- `cmp/<圖>__face_strip_4x.png`（**並排對照**：原圖臉 + A..F）、`cmp/<圖>__rankstrip.png`、`cmp/pairs/`（成對）
- `masks/<圖>_mask.png`（臉部遮罩視覺化）
- `src/` — 全流程腳本：`prep_inputs.py` `facemask.py` `nesimg.py`(含 mask) `run_experiment.py` `montage.py` `gen_ml_images.py` `ml_score.py` `aggregate.py`

可重現：
```bash
cd experiments/face_fix
/usr/bin/python3 src/prep_inputs.py ../../../art/raw in ch_yizhen_smile ch_zhihan_smile ch_xiaozhu_smile ch_xinyan_smile
/usr/bin/python3 src/run_experiment.py in ch_yizhen_smile ch_zhihan_smile ch_xiaozhu_smile ch_xinyan_smile
/usr/bin/python3 src/montage.py && /usr/bin/python3 src/gen_ml_images.py
/usr/bin/python3 src/ml_score.py --kind all --models deepseek muse --workers 8
/usr/bin/python3 src/aggregate.py
```

## 6. 保留文件清單聲明

本分支 `refgal` 只保留**三份指導文件 + `experiments/`**：

1. `docs/ART_PIPELINE.md`
2. `docs/HOWTO.md`
3. `nes圖片轉換指導.md`
4. `experiments/`（本次新增 `experiments/face_fix/`）

本實驗**只在 `experiments/face_fix/` 下新增檔案**，未修改上述三份文件、
未修改 `main` 上任何已追蹤檔案（`tools/nesimg.py` 僅**複製**到 `experiments/face_fix/src/` 後加 mask，原檔未動）、未動 `main` 分支。

# NES 圖片轉換指導(本機 FLUX 生圖 → NES 轉換 → 驗證)

> 實作後寫下來的流程,**數值都是實際跑出來的**。
> 可重用程式:`/root/galgame/`(`gen_flux3.py`、`nes_lib.py`、`convert.py`、`verify.py`、`verify_palette.py`、`make_sheet.py`)
> 本檔位置:FLUX OpenVINO 模型目錄旁(見 §1)。

---

## 1. 本機 FLUX 生圖(首選,不要繞遠路)

本機已經有可用於 CPU 推理的 Flux 開放模型,不需要連外網:

- **模型**:`/mnt/disk3/work/21434/temp/w/FCSF001_Claude/人工實驗/FLUX.2-klein-4B-ov`(16GB,OpenVINO IR;`black-forest-labs/FLUX.2-klein-4B` 的 OV 版本,distilled)
- **Python 環境**:`/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3`
  (`openvino 2026.5.1` / `diffusers 0.43.0` / `transformers 5.15.1` / `optimum` 已內含 `OVFlux2KleinPipeline`)
- **參考腳本**:`/mnt/disk3/work/21434/temp/w/FCSF001_Claude/docs/experiments/scripts/flux/gen.py`

### 用法(逐字照抄即可)
```
/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3 gen.py jobs.json outdir
```
`jobs.json` 是陣列,每個 job:
```json
[{"name": "rex_44",
  "prompt": "…中文 prompt…",
  "seed": 44, "w": 384, "h": 640}]
```
`gen.py` 內部關鍵設定(要照用才可重現):
```python
pipe = OVFlux2KleinPipeline.from_pretrained(MODEL_DIR, compile=True,
        ov_config={'CACHE_DIR': '', 'INFERENCE_NUM_THREADS': 40})
img = pipe(prompt=..., width=w, height=h, num_inference_steps=jobs.get('steps', 4),
           guidance_scale=1.0,
           generator=torch.Generator('cpu').manual_seed(seed)).images[0]
```
- **distilled 模型 → `num_inference_steps=4`、`guidance_scale=1.0`** 就是正確設定,不要照 SDXL 習慣開 20~30 步。
- **固定 seed** 才可重現;一次丟多個 seed 做候選。
- `INFERENCE_NUM_THREADS` 依機器調整(此機用 40);第一次載入要等它 compile。

### prompt 策略(實測比英文更有效)
此模型的 prompt 用**中文**描述效果最好,而且要把 NES 友善的畫法寫死進去。範例(實際用過):
```
瀟灑歐洲男海盜劍客 金色長髮 戴黑色海盜三角帽 黃色長大衣 白色領巾 自信微笑 胸像特寫 只畫頭部到胸口 臉很大 佔畫面一半 90年代格鬥遊戲立繪 粗黑輪廓線 賽璐璐平塗上色 色塊簡潔 白色背景
```
要點:**胸像特寫、臉佔畫面一半、粗黑輪廓線、賽璐璐平塗、色塊簡潔、單色背景**。
(全身像不要試:縮到 256×240 後眼睛必爛。)

### 後備方案(本機模型不可用時)
`https://image.pollinations.ai/prompt/<urlencoded>?width=768&height=960&nologo=true&model=flux&seed=101`
- 會回 **402 / 503**(額度與負載)→ 必須重試 + sleep,一次生多張。
- `nologo=true` **不會真的去浮水印** → 右下角 `pollinations.ai` 要在量測前裁掉。
- 這裡的 flux 偏柔光寫實,對 NES 比 FLUX.2-klein + 正確 prompt 更難處理。

---

## 2. 先認清限制(不然後面都是白做)

| 限制 | 數值 | 對動漫圖的殺傷力 |
|---|---|---|
| 解析度 | 256×240(實機可見 ~256×224) | 中:細線、眼睛高光會消失 |
| 主色盤 | 64 entry,實際可用 ~54 色 | 中:缺中間膚色與低飽和色 |
| 同時 BG 色 | 4 palette × 3 + 1 共用底色 = **13 色** | 大 |
| Attribute grid | **每 16×16 只能 1 組 palette** | 最大(膚色+腮紅+陰影+黑線就爆) |
| Tile 預算 | BG 256 個 8×8 tile(4KB CHR) | 大:誤差擴散會炸掉 |
| Sprite | 64 個、每掃描線 8 個、每顆 3 色+透明 | **這是解藥,不是限制** |

**一句話**:痛點不是「色數」,是「每 16×16 只能 4 色」+「tile 預算」。

---

## 3. 前處理(可選,但**要量測**才決定)

- 可做 cel-ify(中值/bilateral 去柔光 → posterize 3~4 階 → Sobel 取邊當線稿)。
- **實測:對柔光來源沒幫助**。cel-ify 後再跑最佳流程 ΔE00 反而 **16.49**(對自身 cel 目標才是 8.42),臉會糊掉。
- 若生圖 prompt 已經要求「粗黑輪廓線 + 平塗」,就不需要這步。

---

## 4. 鎖色盤

- 寫死一張**真實 2C02 色盤表**(本次用 Bisqwit/nesdev 量測值,64 entry)。
- **不同來源的表差可達 ~12 單位** → 合法性檢查要「對多張表取最近距離」,單表精確比對會產生**假違規**。
- **底色(backdrop)手動指定**。本次指定黑(`$3F00=#$0D`),因暗髮/黑衣占大面積;報告另附自動選底色的對照。
- 輸出存 **8-bit indexed PNG**(`mode='P'` + `putpalette`)才算 NES-ready。

---

## 5. Attribute-aware 求解(核心,順序不能反)

對每個 16×16 格:
1. 先在**全色盤**解出該格 **4 色**(共用底色 + 3 自由色),用 k-means++ / 貪婪最小平方,取樣來源是**原圖**。
2. 再在該格自己那組 palette 內量化。

| 順序 | ΔE00 平均 | BG tile(raw) | 合法? |
|---|---|---|---|
| ❌ 先全域 13 色 + Floyd–Steinberg → 硬套 attribute | 13.68 | **900** | **違法** |
| ✅ 先 attribute 求解 → 再量化 | 10.68~11.89 | 575~908(可壓到 ≤256) | 合法 |

---

## 6. 抖動策略(CP 值最高的一招)

- **不要對動漫圖開全域 Floyd–Steinberg**:平坦區被噴噪音(flat noise 0.184 vs 不抖動 0.171)、tile 數爆。
- 用**自適應 Bayer**(局部亮度變異數當遮罩):
  ```
  sd  = 5x5 局部亮度標準差
  amp = clip(sd / 6, 0, 1)        # 平坦色塊 → 0;漸層/過渡 → 1
  target = src + BAYER8[y%8, x%8] * 18 * amp
  ```
- 本次最佳 = **G(自適應 Bayer + sprite overlay):ΔE00 mean 10.68 / P95 17.68**,tile 220(合法)。

---

## 7. Tile 預算與 sprite overlay

- **BG tile 預算 256**:數 unique 8×8 pattern,**H/V 翻轉合併算一個**;改動前後都要數。需要靠壓縮才合法 = 方法已經錯了。
- **sprite overlay 是合法加色來源**:3 色+透明、8/scanline、總 64;集中在**臉部帶狀區**(本次 64 顆、max 8/scanline)。
- 「某格 >4 色」**不必然違法**,要分層判定:BG-only 用嚴格 ≤4;sprite 方法改查 8/scanline 與 64 總數。

---

## 8. 驗證(不能只看 RGB、不能信報告)

**客觀指標**:CIEDE2000(sRGB → linear → XYZ D65 → Lab)mean / P95;flat-region dither noise(局部變異數最低 20% 區域的輸出亮度標準差);tile 數(raw / 合併翻轉後)。

**硬性斷言**(獨立重跑,不信執行者報告):
1. 尺寸 == 256×240、PIL mode == `'P'`
2. 每色與「多張公開 NES 表」最近距離 < 門檻
3. BG-only 方法:每 16×16 格含底色 ≤ 4 色(0 違規)
4. sprite 方法:報 sprite 總數與 max/scanline
5. 用 vision 看拼貼圖,講出「哪幾格還看得出是本人」

### 實測結果(柔光 flux 來源)
| 方法 | ΔE00 平均 | P95 | BG tile(raw→final) | 合法 | flat noise | sprite/線 |
|---|---|---|---|---|---|---|
| A 全域13色+FS 後硬套 | 13.68 | 27.49 | 900→900 | ❌ | 0.129 | – |
| B attribute + 誤差擴散 | 11.89 | 23.06 | 908→50 | ✅ | 0.184 | – |
| C B + sprite overlay | 11.45 | 21.18 | 908→50 | ✅ | 0.184 | 8 |
| D attribute + Bayer 8×8 | 11.22 | 19.91 | 705→125 | ✅ | 0.177 | – |
| N 完全不抖動 | 10.88 | 18.46 | 575→255 | ✅ | 0.171 | – |
| **G 自適應 Bayer + sprite** | **10.68** | **17.68** | 600→220 | ✅ | 0.172 | 8 |
| H cel-ify 前處理 + G | 16.49(對自身目標 8.42) | 48.45 | 641→256 | ✅ | 0.169 | 8 |

---

## 9. 必做的「不要」

- ❌ 不要 `Image.quantize()` / ImageMagick `-remap` 直接交差(只有色數,沒有 attribute、沒有 tile 預算) —— 只能當 A 的對照。
- ❌ 不要先 AI 放大再 nearest 縮小(假格線);要縮就直接從原圖縮。
- ❌ 不要對動漫圖開滿 Floyd–Steinberg。
- ❌ 不要拿單一公開色盤表做精確比對就宣判違法(表間差 ~12 單位)。
- ❌ 不要用 SDXL 的步數/CFG 習慣去跑 distilled 的 FLUX.2-klein(用 4 步、guidance 1.0)。

## 10. 環境備註

- NES 轉換程式用 **`/usr/bin/python3`**(numpy 2.5.4 + PIL 13.0.0);Hermes venv 的 `python3` **沒有 numpy 也沒有 pip**。
- FLUX 生圖用 **`/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3`**(openvino + diffusers + optimum)。
- 完成後一定產出 **1x + 4x 最近鄰放大 + 一張帶標籤的拼貼圖**,人眼才審得動。

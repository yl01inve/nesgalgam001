# NES 黑白(1-bit 網點)圖片轉換指導

> 專案:**台灣高校 戀愛物語 ～ 同級生 ～**(`nesgalgam001`,MMC5 galgame)。
> 這份是**黑白 / 2 色**版本的完整流程:本機 FLUX 生圖 → 合成 → 網點 → NES 轉換 → 打包 → 驗證。
> 數值都是實際跑出來的;指令都可在本機照抄。
> 彩色版(4 palette、attribute-aware)的作法見另一份 `nes圖片轉換指導.md`。

---

## 0. 一句話與流程總覽

**這款遊戲用「1-bit 黑白 + 2×2 漫畫網點」:** 整張畫面只有黑(`$0F`)與白(`$30`)兩色,
靠 `o2x2` 有序抖動把灰階轉成規則的點陣,形成 90 年代黑白漫畫感。
因為只有 2 色、圖樣高度規則,**全域可共用的 tile 數反而比彩色版少**,CHR 塞得下。

```
art/jobs/jobs_batch1.json            # FLUX 生圖清單(30 job)
        │  tools/flux_gen.py(FLUX.2-klein-4B OpenVINO, steps=4, guidance=1.0)
        ▼
art/raw/{ch,bg,cg}_*.png             # 立繪 384×480 / 背景與 CG 512×480
        │  tools/compose.py           # 背景縮 256×240、去背貼立繪、畫對話框
        ▼
art/scenes/*.png                     # 296 張 256×240 彩色合成圖(+ title)
        │  tools/make_ht.py           # IM o2x2 網點 + 臉部去網點
        ▼
art/scenes_ht/*.png                  # 296 張 1-bit PNG(約 1.0 MB, mode=1)
        │  tools/reconvert_all.py --palette tools/palette_bw.json
        ▼
art/nes/*.npz (+ _prev/_4x)          # per-screen tiles / nt / pos_pal / palette
        │  tools/pack_chr.py          # 全域色盤 → 跨畫面共用 tile → CHR 分窗打包
        ▼
art/nes/chr.bin, screens.json, …     # 1 MiB CHR(256×4 KiB banks)
        │  tools/build.py             # 與 6502 引擎、字型、劇本組成 iNES
        ▼
nesgalgam001.nes                     # MMC5,1,572,880 bytes
        │  tools/build_web.py
        ▼
docs/                                # GitHub Pages 可玩 jsnes demo
```

四步指令(改素材後照這個順序):

```bash
cd <repo>
/usr/bin/python3 tools/make_ht.py
/usr/bin/python3 tools/reconvert_all.py --scenes art/scenes_ht \
      --outdir art/nes --palette tools/palette_bw.json
/usr/bin/python3 tools/pack_chr.py
/usr/bin/python3 tools/build.py
```

---

## 1. 生圖:FLUX.2-klein-4B(OpenVINO,本機 CPU)

同本機其他專案,直接用這顆模型,不要繞外網。

| 項目 | 值 |
|---|---|
| 模型 | `/mnt/disk3/work/21434/temp/w/FCSF001_Claude/人工實驗/FLUX.2-klein-4B-ov`(OV IR,distilled,~16 GB,**不進 git**) |
| 執行檔 | `/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3` |
| 產生器 | `tools/flux_gen.py`(`OVFlux2KleinPipeline`) |
| 清單 | `art/jobs/jobs_batch1.json` |
| 產物 | `art/raw/` |

### 關鍵參數(照用才可重現)

```python
pipe = OVFlux2KleinPipeline.from_pretrained(MODEL, compile=True,
        ov_config={'CACHE_DIR': '', 'INFERENCE_NUM_THREADS': 40})
img = pipe(prompt=..., width=w, height=h,
           num_inference_steps=4,          # distilled 模型:4 步就對
           guidance_scale=1.0,             # 固定 1.0
           generator=torch.Generator('cpu').manual_seed(seed)).images[0]
```

- `CACHE_DIR` **必須是空字串**(設快取目錄會讓第二次載入後輸出變亂碼)。
- 固定 `seed` 才可重現;一次多丟幾個 seed 挑候選。
- 一次 job 約 10 秒(CPU,40 threads)。

### job 清單(`art/jobs/jobs_batch1.json`,共 30 筆)

| 類型 | 尺寸 | seeds | 張數 |
|---|---|---|---|
| `ch_<girl>_{smile,shy}` 立繪 | **384×480** | 1000 / 1001(宜臻)、1010 / 1011(語彤)、1020 / 1021(心妍)、1030 / 1031(羽晴)、1040 / 1041(筱筑)、1050 / 1051(芷涵) | 12 |
| `bg_<地點>` 舞台 | **512×480** | 2000–2011 | 12 |
| `cg_<事件>` 過場 | **512×480** | 3000–3005 | 6 |

地名:class / hall / library / gym / roof / yard / nurse / music / gate / shop / sakura / club。
CG:festival / sports / sunset / rain / beach / graduation。

### prompt 策略(實測,中文最有效)

通用尾段固定寫死「NES 友善畫法」,前面換角色/地點:

```
[主體描述] 胸像特寫 只畫頭部到胸口 臉很大 佔畫面一半 置中
單色純色背景 90年代日系動畫風格 賽璐璐平塗上色 粗黑輪廓線 色塊簡潔 輪廓清晰 高對比
```

實際範例(立繪):

```
台灣高中女學生 張羽晴 籃球社王牌 橘紅色俐落短髮 小麥色健康膚色 運動外套 開朗大笑
活力 表情臉紅害羞 眼神游移 胸像特寫 只畫頭部到胸口 臉很大 佔畫面一半 置中
單色純色背景 90年代日系動畫風格 賽璐璐平塗上色 粗黑輪廓線 色塊簡潔 輪廓清晰 高對比
```

要點:
- **背景一定要「單色純色」** → 後面去背才乾淨(見 §3 的坑)。
- 同一角色內服裝/頭髮/配件不要同色系;角色之間主色分開。
- 立繪**只做胸像**(全身縮到 256×240 後眼睛必爛)。
- 不要在 prompt 裡要求色數,規格由轉換端負責。

---

## 2. 合成:`tools/compose.py`

把背景與立繪併成 256×240 的遊戲畫面,並畫對話框。

| 步驟 | 內容 |
|---|---|
| 背景 | `bg_*.png`(512×480)→ `LANCZOS` 縮成 **256×240** |
| 立繪 | `ch_<girl>_<expr>.png`(384×480)→ 去背(見下)→ 依 alpha bbox 裁切(左右各留 2px)→ **等比縮到高 190**,寬 >200 時改以寬 200 為準 → 貼在 `y = 190 - h` |
| 水平位置 | `l` → x=20;**`r` → x=256-w-20**;`c` → 置中 |
| 對話框 | `y 192–239` 填 `(16,16,48)`,上緣與左右下緣各 1px 線 `(200,200,220)` |

### 去背 `remove_bg_to_alpha(img, thresh=32, dilate=2)`

1. 取 `arr[0,0]`(左上角)當背景色;亮度 `sum(bg) > 600` 用 `thresh=32`,否則 `42`。
2. **深色描邊當牆**:`dark = 亮度 < 100`,把 `dark` 用 3×3 膨脹 **2 次**;膨脹後的像素不參與移除。
3. 從影像四邊對「離背景色 < thresh 且不在牆上」的像素做 **4-連通 flood fill**,填到的設為透明(alpha=0)。

> **為什麼要「描邊當牆」(重要坑)**
> 原本只做 flood fill。立繪 `ch_yuqing_smile.png` 是**白色水手領 + 白色背景**,白領和背景顏色相連,
> flood fill 就從領口一路灌進胸口,把整片白領挖掉 → 合成後胸口透出背景(破洞)。
> 深色描邊膨脹當牆後就擋住了,而且實測**其他角色也有同樣的隱性破洞,一起被修好**。
> A/B 對照(2× 放大)確認:舊法有破洞、新法無破洞且**沒有白色殘影/光暈**。

### 場景清單

`tools/script_zh.py` 決定要哪些 `(bg, ch, expr, pos)` 組合;`compose.py` 會收集後輸出
`art/scenes/<bg>__<girl>_<expr>__<pos>.png` 與 `cg__<event>.png`,共 **296 張** + `title.png`,
並同步複製到 `art/gallery/`。

---

## 3. 黑白網點:`tools/make_ht.py`

```bash
/usr/bin/python3 tools/make_ht.py                       # 預設 o2x2, level 10%,90%, 臉部去網點
/usr/bin/python3 tools/make_ht.py --no-face-clean
/usr/bin/python3 tools/make_ht.py --face-thr 130
/usr/bin/python3 tools/make_ht.py --map h4x4a           # 換網點
```

每張等於跑:

```bash
magick <scene>.png -colorspace gray -level 10%,90% -ordered-dither o2x2 <out>.png
```

產出是 **mode=1 的 1-bit PNG**,296 張約 **1.0 MB**。
ImageMagick 版本:**7.1.2-18**(`/usr/bin/magick`)。

### 為什麼是 `o2x2`

- `o2x2`(別名 `2x2`)是**散佈式(dispersed)** 2×2 網點,是這顆 IM 有的**最細**選項。
- 真正的「網點(screentone)」家族最細只到 **h4x4**;`o2x2` 不屬於 halftone 家族但仍是最細、最像報紙網點者。
- 本機可用的 map(來自 `/etc/ImageMagick-7/thresholds.xml`):
  `threshold`/`1x1`、`checks`/`2x1`、`o2x2`(=`2x2`)、`o3x3`、`o4x4`、`o8x8`、
  `h4x4a`/`h4x4o`、`h6x6a`/`h6x6o`、`h8x8a`/`h8x8o`、`h16x16o`、`c5x5b/w`、`c6x6b/w`、`c7x7b/w`。
- **不存在**:`h2x2*`、`h3x3*`、`h10x10a`、`h12x12a`、`h16x16a`。
- `-level 10%,90%` 先做對比拉伸,避免整張糊成灰。

### 臉部去網點(face-clean,預設開)

**問題**:`o2x2` 會把膚色漸層打成密密麻麻的點,人臉看起來髒、雜點多
(張羽晴選人畫面 `class__yuqing_smile__c` 最明顯)。

**作法**(`make_ht.py` 內建,轉網點前先處理):
1. 膚色遮罩:`R>185 且 G>150 且 B>100 且 R>G 且 G≥B 且 25 < R-B < 140 且 R<253`。
2. 取 **4-連通且面積 ≥ 500 像素**的膚色區塊(濾掉木桌等背景雜點)。
3. 這些區塊中**亮度 ≥ 115** 的像素**直接壓成純白 255**;亮度 <115 的(眼睛、眉、嘴、下巴描邊)保留。
4. 之後才進 `o2x2`。

結果:臉 = 乾淨白底 + 清楚黑線,不上網點;頭髮/制服/背景的網點層次不變。
參數:`--face-thr`(預設 **115**)、`--no-face-clean` 可關。實際 296 張中有 **267 張**被壓白。

---

## 4. NES 轉換:`tools/nesimg.py` + 固定 2 色色盤

```bash
/usr/bin/python3 tools/reconvert_all.py --scenes art/scenes_ht \
        --outdir art/nes --palette tools/palette_bw.json
```

`tools/palette_bw.json`(16 個 NES 色號):

```json
[15,48,48,48, 15,48,48,48, 15,48,48,48, 15,48,15,15]
```

| palette | 內容 | 用途 |
|---|---|---|
| 0 / 1 / 2 | `[$0F,$30,$30,$30]` = 黑 + 白 | 畫面本體 |
| 3(UI) | `[$0F,$30,$0F,$0F]` = 黑、白、黑、黑 | 中文字(白字 + 黑描邊) |

> NES 色號對照:`$0F = (0,0,0)` 黑、`$30 = (255,255,255)` 白。

`nesimg.convert(img, palette=...)` 的重點:
- 給定 `palette` 就**跳過 k-means 求色盤**,直接用固定色盤 → 這是**跨畫面共用 tile 的前提**。
- 每個 8×8 tile 挑誤差最小的 palette(MMC5 **ExRAM mode 1** 的 per-tile 擴充屬性)。
- 因為輸入已經是 1-bit 黑/白,**抖動在 2 色下等於無效果**。
- tile 去重後寫 `art/nes/<name>.npz`,並輸出 `_prev.png`(重建預覽)、`_4x.png`(4 倍近鄰放大,方便人眼/視覺模型檢查)。

實測輸出:296 張,**sum unique tiles = 158,610**,單張最多 779(title)。

---

## 5. 打包與建置:`pack_chr.py` → `build.py`

### `pack_chr.py`
- 輸入:`art/nes/*.npz` + `art/font/fusion-pixel-12px-monospaced-zh_hant.bdf`(Fusion Pixel,OFL)+ `tools/script_zh.py`。
- 輸出:`art/nes/chr.bin`(**1 MiB = 256 × 4 KiB banks**)、`screens.json`、`glyph_map.json`、`pack_report.md`。
- 把畫面切成 **4 個 window**(jsnes/MMC5 一窗最多 64 banks),每窗 `CHR 4k bank = (chrUpperBits<<6)|(exByte&0x3f)`。

實測:

```
windows = 4, cap = 64 banks/window
window 0: screens=49  glyphs=399 gbanks=7 ibanks=37 total=44
window 1: screens=95  glyphs=470 gbanks=8 ibanks=44 total=52
window 2: screens=100 glyphs=431 gbanks=7 ibanks=52 total=59
window 3: screens=52  glyphs=307 gbanks=5 ibanks=29 total=34
total banks used = 189 / 256
```

### `build.py`
- 輸入:`chr.bin`、`screens.json`、`palette.json`、`glyph_map.json`、`script_zh.py`、`src/engine.s`、`src/game.c`、`cfg/engine.cfg`。
- 工具鏈:`ca65 / cc65 / ld65 / cl65`(`/usr/bin`),`src/engine.s` palette 表要與 `tools/palette_bw.json` 一致。
- 輸出:`build/nesgalgam001.nes`(iNES **MMC5**,PRG 512 KB、CHR 1 MB)、`build/build_meta.json`。

實測(`build/build_meta.json`):

| 項目 | 值 |
|---|---|
| screens | 296 |
| blob_bytes | 472,303 / 507,904 |
| packed_screen_bytes | 435,229 |
| glyph_entries | 1,607 |
| n_texts / n_programs | 420 / 12 |
| palette | `[15,48,48,48,15,48,48,48,15,48,48,48,15,48,15,15]` |
| ROM | 1,572,880 bytes,md5 `462c46dd26d7239d1b47f330c17aad2d` |

### 中文字(順手記)
- 用 Fusion Pixel 12px 等寬繁中 BDF(OFL)子集化。
- 字要 **1px 白筆畫 + 1px 黑描邊**:早期做成「白字 + 右下白陰影」,在 palette3 全白時變**白底白字鬼影**;
  改成「白筆畫(idx 1)+ 八方向黑描邊(idx 2)」並把 palette3 設 `[$0F,$30,$0F,$0F]` 才正常。

---

## 6. 網頁 demo:`tools/build_web.py`

- 產 `docs/index.html` + `docs/nesgalgam001.nes` + `docs/jsnes.min.js` + `docs/jsnes-LICENSE.txt` + `docs/cover.png`。
- **jsnes 按鍵一定要傳「數字常數」,不能傳字串**(踩過的大坑):
  `jsnes.Controller.BUTTON_A=0, B=1, SELECT=2, START=3, UP=4, DOWN=5, LEFT=6, RIGHT=7`。
  早期寫 `nes.buttonDown(1,'BUTTON_RIGHT')`,查表 `state['BUTTON_RIGHT']` 永遠讀不到 → **網頁全部按鍵失效**。
  正確:`function bcode(b){return jsnes.Controller[b];}` 之後 `nes.buttonDown(1, bcode('BUTTON_RIGHT'))`。
- 遊戲預設**手動**(人操作);按 SELECT 切換 CPU 自動;任何非 SELECT 鍵都會交還控制權。

---

## 7. 驗證(每次重建都要跑)

```bash
/usr/bin/python3 tools/build.py       # 內建 self-verify
/usr/bin/python3 tools/verify_pack.py
/usr/bin/python3 tools/verify_gallery.py
/usr/bin/python3 tools/verify_p3.py
/usr/bin/python3 tools/build_web.py
```

通過標準(現況):

| 檢查 | 結果 |
|---|---|
| `build.py` blob self-verify | `records=296 fails=0 worst_diff=0` |
| `verify_pack.py` | 296/296,fails 0 |
| `verify_gallery.py` | `RESULT: PASS` |
| `verify_p3.py` | `screen 30/30`, `text 4/4` |
| 18000 格自動播放 | `errors=0` |

### 用視覺模型做「人眼檢查」(本機,不用外網)

本機有 OpenAI 格式的視覺入口,可以把圖丟進去問:

```
POST http://127.0.0.1:21000/v1/chat/completions
model: muse / glm / deepseek / qwen35
content: [{"type":"text","text":"…繁體中文提問…"},
          {"type":"image_url","image_url":{"url":"data:image/png;base64,<b64>"}}]
```

用法建議:
- 做 **A/B 並排圖**(左舊右新,2× 放大)再問「哪邊破洞/有白邊」,比單張問準。
- 檢查去背破洞,也可以**量化**:把 alpha 攤在**洋紅底**上看,或數「胸口區域透明比例」。
- 注意模型會偶爾幻覺;關鍵結論還是要用像素比對佐證(例如「角色區 y<191 是否逐像素等於純背景」)。

---

## 8. 指導原則與踩過的坑

| 坑 | 症狀 | 解法 |
|---|---|---|
| **白衣服 + 白背景** | 去背把白衣領/胸口挖穿,透出背景 | 深色描邊膨脹 2px 當牆再 flood fill(§2) |
| **臉被網點蓋滿** | 人臉髒、雜點多 | 膚色區亮部壓純白,只留五官線(§3) |
| **字變鬼影/白底白字** | 對話文字糊成一團 | 1px 白筆畫 + 八方向 1px 黑描邊;palette3 `[$0F,$30,$0F,$0F]` |
| **網頁按鍵全死** | PC Chrome 實體鍵無反應 | jsnes 傳**數字**常數,不是字串(§6) |
| **只會自動輪播** | 不按鍵也在跑路線 | 預設 `auto_mode=0`(手動);SELECT 才開 CPU |
| **以為要 NROM** | 想省 mapper | 不可能:mapper 0 的 PRG ≤32KB、CHR 8KB,距需求約 16×/97× |
| **想用 sprite 畫背景** | 想省 CHR | 不行:BG 是 nametable,sprite 最多 64 顆/8 條/掃描線,蓋不滿且不省 CHR |
| **想改灰階** | 覺得彩色轉灰階會更乾淨 | 實測**更差**:NES 真正的灰只有約 6 階,會嚴重條帶;黑白網點才是對的路 |

其他事實:
- 這款是 **BG-only 引擎**(沒有用 OAM/`$2003`/`$2004`/`$4014` sprite)。
- MMC5 ExRAM 只用來做 per-tile 4-palette 屬性;黑白版其實用不到。
- 解析度痛點不是「色數」,是 `256×240` 下眼睛高光會消失 → 所以 prompt 一定要「臉佔畫面一半」。

---

## 9. 指令速查

```bash
# 生圖(需要 OpenVINO FLUX 環境)
/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3 tools/flux_gen.py \
        art/jobs/jobs_batch1.json art/raw

# 合成 256×240(+ title / gallery)
/usr/bin/python3 tools/compose.py

# 黑白網點(+ 臉部去網點)
/usr/bin/python3 tools/make_ht.py

# NES 轉換(固定 2 色色盤)
/usr/bin/python3 tools/reconvert_all.py --scenes art/scenes_ht \
        --outdir art/nes --palette tools/palette_bw.json

# 打包 + 建置
/usr/bin/python3 tools/pack_chr.py
/usr/bin/python3 tools/build.py

# 驗證 + 網頁
/usr/bin/python3 tools/verify_pack.py
/usr/bin/python3 tools/verify_gallery.py
/usr/bin/python3 tools/verify_p3.py
/usr/bin/python3 tools/build_web.py

# 上線後確認(等 Pages 部署完)
curl -s https://yl01inve.github.io/nesgalgam001/nesgalgam001.nes | md5sum
```

---

## 10. 環境版本

| 項目 | 版本 / 路徑 |
|---|---|
| 生圖模型 | FLUX.2-klein-4B(OV),distilled,steps=4,guidance=1.0 |
| OpenVINO 環境 | `/mnt/disk3/work/21434/temp/w/_fcwork/ovx/bin/python3` |
| ImageMagick | 7.1.2-18 |
| 6502 工具鏈 | ca65 / cc65 / ld65 / cl65(`/usr/bin`) |
| Python | `/usr/bin/python3`(+ numpy / Pillow) |
| 字型 | `art/font/fusion-pixel-12px-monospaced-zh_hant.bdf`(Fusion Pixel,OFL) |
| 網頁模擬器 | jsnes(MIT),Node v22 可做 headless 測試 |
| ROM | MMC5(mapper 5),PRG 512 KB,CHR 1 MB,`nesgalgam001.nes` 1,572,880 bytes |

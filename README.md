# 台灣高校 戀愛物語 ～ 同級生 ～

一款在**紅白機 (NES / Famicom)** 與 **Game Boy (DMG)** 上實作的**台灣高校後宮 gal game**，採《同級生》式的行程／好感度／事件 CG 玩法。NES 版使用 **MMC5 (mapper 5)** 擴充晶片，PRG 512 KB、CHR 1 MB；Game Boy 版使用 **MBC5**、4 MB ROM、160×144 四色。

> 本作為本機 AI (FLUX) 生成美術 + 自製 cc65 / GBDK 引擎的技術展示，無版權疑慮，公開釋出。

## 線上遊玩 (GitHub Pages) — NES / Game Boy 雙版本

**https://yl01inve.github.io/nesgalgam001/**

頁面上方的版本切換可即時切換兩個版本（Game Boy 版使用 [WasmBoy](https://github.com/torch2424/wasmBoy) 網頁模擬器、NES 版使用 [jsnes](https://github.com/bfirsh/jsnes)）；也可用直接連結：

- Game Boy 版（預設）：**https://yl01inve.github.io/nesgalgam001/?v=gb**
- NES 版：**https://yl01inve.github.io/nesgalgam001/?v=nes**

開啟後預設為 **手動操作**：標題畫面用 `◀ ▶` 選女角、按 `X`（A）開始。**按 SELECT（或畫面按鈕）才切換成 CPU 自動遊玩**；自動中按任一鍵即可接手控制。

## Game Boy 版本（`Gameboy` 分支）

`Gameboy` 分支以 GBDK-2020（C + SDCC）移植成 **DMG 相容、160×144、4 色** 的 Game Boy ROM：`nesgalgam001.gb`（4 MB、MBC5、標題 `NESGALG001GB`）。

- **完全不新增美術**：沿用既有 `art/scenes/*.png` 與 `art/font/…bdf`。場景以 4×4 Bayer 網點轉成 4 色，再用 tile clustering 壓到每畫面 ≤256 個 8×8 BG tiles（Game Boy BG map tile index 只有 8-bit）；文字、HUD、圖片回顧頂欄皆由既有字型與劇本預先渲染成 frame。
- **內容完整移植**：6 位女角路線、全部對話／選項／結局、好感度 HUD、296 張圖片回顧、標題選角、SELECT CPU 自動遊玩皆與 NES 版相同。
- **操作**：方向鍵移動／選擇；A 或 START 確認／推進對話；B 進入圖片回顧；SELECT 切換自動遊玩。圖片回顧中 LEFT/RIGHT ±1、UP/DOWN ±10、A/START 返回標題。
- **驗證**：`gameboy/tools/verify_gb.py` 使用 PyBoy 無頭模擬，逐像素比對 886 個畫面（全部 296 張回顧圖、6 條路線＋結局、所有台詞／選項／HUD／自動遊玩序列），全部通過；截圖見 `verify/gb/contact_sheet.png`。
- **網頁試玩**：`docs/index.html`（原始碼版控於 `gameboy/web/index.html`）可在 NES 與 Game Boy 間切換；Game Boy 使用自帶的 WasmBoy 單檔模擬器（`gameboy/web/wasmboy.wasm.umd.js`）與 `docs/nesgalgam001.gb`。

需要 GBDK-2020 4.6.0（預設 `/opt/gbdk`，可用 `GBDK_HOME` 指定）、Python 3（numpy、Pillow），驗證另需 `pyboy`：

```sh
cd gameboy
make                    # 產生 gameboy/build/nesgalgam001.gb 與根目錄 nesgalgam001.gb
make verify             # 無頭模擬逐畫面驗證，並輸出 verify/gb/ 截圖與 summary
# 或直接執行：
python3 tools/build_gb.py
python3 tools/verify_gb.py --shots-dir ../verify/gb
```

## 遊戲內容

- **6 位女角**：林宜臻（學生會長）、陳語彤（青梅竹馬）、黃心妍（圖書委員）、張羽晴（籃球社王牌）、吳筱筑（音樂班）、蘇芷涵（園藝社）。
- **日程／地點／好感度**：多條路線、對話選項加減好感度。
- **事件 CG／圖片回顧**：全數 CG 與立繪，圖片回顧模式預設開啟，可翻頁瀏覽。
- **CPU 自動遊玩**：按 SELECT 切換，讓 ROM 自己送輸入連續跑完整條路線至結局（≥30 分鐘實測，見 `logs/`）；再按任一鍵即可接手。
- 畫面含 **296 張 256×240 場景**（立繪＋對話框）、**1,624 個中文字圖**（2×2 tiles，ExRAM mode1）。
- **黑白漫畫網點美術**：場景先以 ImageMagick 2×2 網點（`o2x2`）轉成 1-bit 黑白再進 NES 轉檔，帶有漫畫／網點紙質感。

## 操作

**標題畫面（選女角）**：用 `◀ ▶` 在 6 位女角間切換（畫面顯示該女角立繪、姓名與稱號），按 `X`（A）開始她的路線；`Z`（B）進入圖片回顧。

| 按鍵 | 功能 |
|---|---|
| 方向鍵 | 移動 / 選擇（標題：◀▶ 選女角） |
| X | A 鈕（確認 / 推進對話） |
| Z | B 鈕（取消 / 圖片回顧） |
| Enter | START（選單） |
| Shift | SELECT（切換 CPU 自動遊玩） |

手機可用網頁上的虛擬按鍵。

## 專案結構

```
src/            cc65 組語/C 原始碼（engine.s、game.c）
tools/          建置與驗證工具
  build.py        打包 ROM（PackBits + glyph + 劇本 → PRG/CHR）
  build_web.py    產生 docs/ 網頁 demo
  script_zh.py    中文劇本（路線/對話/選項/結局）
  pack_chr.py     立繪/場景 → NES tiles 轉換
  make_ht.py      場景 → 1-bit 漫畫網點 (ImageMagick -ordered-dither)
  check_render.py 逐 tile 渲染驗證
  jsnes_run.mjs   jsnes 無頭執行/截圖
art/            美術素材（scenes/ 場景、nes/ CHR 與色盤、gallery/ 回顧圖）
docs/           GitHub Pages 網頁 demo（index.html + jsnes + ROM）
cfg/            ld65 linker config (MMC5)
gameboy/        Game Boy 版本：src/main.c、tools/build_gb.py、tools/verify_gb.py、Makefile
verify/         驗證截圖與多模態模型原始回應
supervisor/     開發歷程與狀態
```

## 建置

需要 `cc65`（`ca65`/`ld65`/`cl65`）與 `/usr/bin/python3`（numpy、Pillow）。

```sh
/usr/bin/python3 tools/build.py          # -> build/nesgalgam001.nes
/usr/bin/python3 tools/build_web.py      # -> docs/ (Pages demo)
```

本作目前是 **1-bit 漫畫網點** 美術，完整重建流程（需要 ImageMagick 的 `magick`）：

```sh
/usr/bin/python3 tools/make_ht.py                       # art/scenes -> art/scenes_ht (o2x2)
/usr/bin/python3 tools/reconvert_all.py \
    --scenes art/scenes_ht --outdir art/nes \
    --palette tools/palette_bw.json                     # 場景 -> NES tiles (黑白 2 色盤)
/usr/bin/python3 tools/pack_chr.py                      # -> art/nes/chr.bin + screens.json
#   把 src/engine.s 的 palette 16 bytes 改成 tools/palette_bw.json 的內容
/usr/bin/python3 tools/build.py                         # -> nesgalgam001.nes
/usr/bin/python3 tools/build_web.py                     # -> docs/
```

驗證（jsnes）：

```sh
node tools/jsnes_run.mjs build/nesgalgam001.nes --frames 600 --no-clip --outdir /tmp/chk
/usr/bin/python3 tools/check_render.py /tmp/chk/frame_000600.png --auto
```

## 授權

- 本專案程式與美術：公開發布。
- 內含模擬器核心 [jsnes](https://github.com/bfirsh/jsnes)，依 **MIT License**（見 `docs/jsnes-LICENSE.txt`）。

# deliverables.md — nesgalgam001 成品清單

> 規則:未實測者標 **UNVERIFIED**,不得當成已完成。更新時間 2026-12-30 18:02。

## 目前狀態
- ✅ P0/P1/P2(打包與渲染)完成並逐像素驗證。
- 🟡 P3(遊戲邏輯/中文對話):中文對話、標題流程、選項、好感度、CPU 自動遊玩皆已實作並實測;唯 **圖片回顧模式尚未實作**。
- ✅ 公開發佈:GitHub repo 與 Pages 已啟用。
- ❌ 尚未 DONE:圖片回顧模式、FLUX 真 CG、最終雙模型多模態驗證、FINAL_REPORT。

## ROM
- `build/nesgalgam001.nes`(= `./nesgalgam001.nes`):1,572,880 bytes(16 header + 524,288 PRG + 1,048,576 CHR)
- iNES:PRG 32×16K、CHR 128×8K、mapper 5(MMC5)、byte6 `0x52`、byte7 `0x08`、RESET `$E000`
- 內容 blob:`glyph 6504 B / 1624 字`、`text 26496 B / 414 筆`、`flow 2298 B / 12 programs`、`title_idx 55`、`blob 484404 / 507904 B(30/31 banks)`

## 圖形資源
- 場景圖:**296 張 256×240**(289 立繪 + 6 CG + title)
- CHR:`art/nes/chr.bin` = 1 MiB;**用 253/256 banks**(W0:63、W1:64、W2:64、W3:62)
- 全域色盤 `[15,32,48,16, 15,0,7,22, 15,54,55,16, 15,48,16,12]`;文字 palette3
- glyph:**1,624 字**
- 素材:`art/scenes/`(296 PNG)、`art/gallery/`、`art/nes/`(chr.bin + screens.json + glyph_map.json + palette.json)

## 驗證(實測)
- 打包自解:`records=296 fails=0 worst_diff=0`
- `tools/verify_pack.py` / `tools/verify_pack_b.py`(B 獨立):296/296、glyph 全通過、palette 一致 PASS
- jsnes 逐像素:`verify_rom.mjs`+`verify_rom.py` → **296/296 exact,worst_diff=0**;`check_render.py` 抽樣 25 張全 **960/960**
- **CPU 自動遊玩 30 分鐘(本回合新增)**:
  - `node tools/track_game.mjs build/nesgalgam001.nes 108000 logs/track_autoplay_30min.log`
  - 結果:**frames=108000(=1800 s=30 min)、errors=0、programs_seen=0..11(6 路線 + 6 結局全到)、unique_screens=295**
  - 證據:`verify/p3/autoplay_30min.log`(71 KB)、`verify/p3/track_20k.log`
- 雙模型多模態(初測,非最終):`verify/verA.json`(deepseek)、`verify/verB.json`(muse)
  - muse 對 placeholder `cg__beach` 判破圖 → 待 FLUX 真圖後重驗

## 玩法實測
- CPU 自動遊玩 ≥30 分鐘:**✅ 已實測(108000 frames,errors=0)**——見上。
- 完整一輪(標題→選角→對話→事件→CG 回顧→結局):**部分**(標題→路線→對話→選項→好感度→結局 已驗;**CG 回顧模式尚未實作**)。
- 圖片回顧預設全開:**❌ UNVERIFIED(尚未實作)**。

## 公開發佈
- repo `https://github.com/yl01inve/nesgalgam001`:**✅ 已建立(public)、已 push(commit b9d01df)**
- Pages `https://yl01inve.github.io/nesgalgam001/`:**✅ 已啟用(source: main /docs,建置中)**
- 網頁 demo:`docs/index.html` + `docs/nesgalgam001.nes` + `docs/jsnes.min.js`(MIT)+ `docs/jsnes-LICENSE.txt`;`tools/build_web.py` 可重建;已用 jsnes.min.js 實測載入 ROM 1200 frames OK。
- `README.md`:**✅ 已建**(玩法/操作/demo/建置/授權)。

## 主要檔案
- 引擎:`src/engine.s`、`src/game.c`;打包:`tools/build.py`;劇本:`tools/script_zh.py`
- 網頁:`tools/build_web.py`、`docs/`
- 驗證:`tools/check_render.py`、`tools/mk_test_screen.py`、`tools/verify_pack.py`、`tools/verify_pack_b.py`、`tools/jsnes_run.mjs`、`tools/track_game.mjs`
- 報告:`tools/build_report.md`、`art/nes/pack_report.md`、`verify/render/*`、`verify/p3/*`

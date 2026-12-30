# deliverables.md — nesgalgam001 成品清單

> 規則:未實測者標 **UNVERIFIED**,不得當成已完成。更新時間 2026-12-30 17:48。

## 目前狀態
- 階段:P2(渲染/打包)**完成並逐像素驗證**;P3(遊戲邏輯/中文對話)**進行中**。
- 距 DONE:遊戲邏輯、CPU 自動遊玩、圖片回顧、FLUX 真 CG、雙模型最終驗收、GitHub Pages 尚未完成。

## ROM
- `build/nesgalgam001.nes`(= `./nesgalgam001.nes`):1,572,880 bytes(16 header + 524,288 PRG + 1,048,576 CHR)
- iNES:PRG 32×16K、CHR 128×8K、mapper 5(MMC5)、byte6 `0x52`、byte7 `0x08`、RESET `$E000`
- SHA-256:`7fb99d625a2ded05a06f1d18c81263f7689d03de8bd5895b419c181602cfc781`
- 凍結驗證快照:`verify/verified_snapshot/nesgalgam001.nes`(md5 `58ef5df97fb3055fa35ad7ecfea36060`)

## 圖形資源
- 場景圖:**296 張 256×240**(289 (bg,ch,expr,pos) + 6 CG + title),含底部 48px 對話框
- CHR:`art/nes/chr.bin` = 1 MiB = 256×4 KiB;**用 253/256 banks**
  - W0:63、W1:64、W2:64、W3:62 banks
- 全域色盤 `[15,32,48,16, 15,0,7,22, 15,54,55,16, 15,48,16,12]`;文字 palette3
- glyph:**1,556 字**(W0 415、W1 430、W2 391、W3 320)
- 素材:`art/scenes/`(296 PNG)、`art/nes/`(npz + chr.bin + screens.json + glyph_map.json + palette.json)

## 驗證(實測)
- 打包自解:`records=296 fails=0 worst_diff=0`
- `tools/verify_pack.py`:296/296 maxdiff 0 PASS
- `tools/verify_pack_b.py`(worker B 獨立):296/296、glyph 1556 全通過、palette 一致 PASS
- jsnes 逐像素(worker A):296/296 對 `_prev.png` maxdiff 0、errors=0
- 本回合 `tools/check_render.py`:cg__beach 960/960;25 張抽樣(W0–W3)全 960/960(`verify/render/sweep25.txt`)
- 雙模型多模態(初測,非最終):`verify/verA.json`(deepseek)、`verify/verB.json`(muse)
  - muse 對 `cg__beach` 判破圖 → 因該 CG 仍為 placeholder,待 FLUX 真圖後重驗

## 玩法實測
- CPU 自動遊玩 ≥30 分鐘:**UNVERIFIED(尚未實作)**
- 完整一輪(標題→選角→對話→事件→CG 回顧→結局):**UNVERIFIED**
- 圖片回顧預設全開:**UNVERIFIED**

## 公開發佈
- repo `https://github.com/yl01inve/nesgalgam001`:**尚未建立/上傳**
- Pages `https://yl01inve.github.io/nesgalgam001/`:**尚未啟用**

## 主要檔案
- 引擎:`src/engine.s`、`src/game.c`;打包:`tools/build.py`
- 驗證:`tools/check_render.py`、`tools/mk_test_screen.py`、`tools/verify_pack.py`、`tools/verify_pack_b.py`、`tools/jsnes_run.mjs`
- 報告:`tools/build_report.md`(STATUS: DONE)、`art/nes/pack_report.md`、`verify/render/*`

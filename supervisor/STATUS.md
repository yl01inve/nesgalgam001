RUNNING
階段:P4 gallery 由 A4 收尾(正在跑 30 分鐘自動遊玩驗證);P5 色盤/色偏修正由 B5=muse 執行中(重轉 296 場景);Pages 仍受阻
已完成:① **CG 變棕真因定位並修好**:全域 NES 色盤沒有鮮藍色,導致藍天量化成棕色。已在 `tools/nesimg.py` 加 `_ensure_blue()`(重算 296 場景的全域色盤 = `[15,32,33,16, 15,0,7,22, 15,54,55,16, 15,48,16,12]`,只把重複白換成 0x21 亮藍);`cg__beach` 的 `de00_mean` 由 **19.80 → 12.82**、p95 36.4→25.3,tiles 301,立繪場景無退化。preview 存 `verify/palette_fix/` 與 `art/nes_test/cgfix/` ② 新增可重現工具 `tools/reconvert_all.py`(重算色盤→重轉全部→寫 npz/preview/global_palette.json)③ 重啟 **B5=muse** 執行「重轉→重打包→重建 ROM→驗證」,並要求先等 A4 結束才 `build.py`(避免同時寫 ROM)④ **B4=muse 已完成**獨立多模態工具 `tools/verify_multimodal.py` 與 24 筆原始回應(`verify/multimodal/`、`verify/verA2.json`、`verify/verB2.json`):12 張圖 deepseek/muse 皆判**無全黑/無當機**,唯一問題是色偏 CG(現正修)⑤ A4=deepseek 已實作 gallery(`ST_GALLERY`,標題按 B 進入、296 張可瀏覽),正跑 30 分鐘自動遊玩
卡點:① Pages 仍無法部署(legacy errored、gh-pages build 卡 building、site 404)→ 環境層限制 ② 色盤修正後需確認 CHR ≤256 banks(原 253/256,可能吃緊)③ FLUX 抖動(flat_noise 立繪約 2.0)可再改善 ④ 最終 A/B 多模態驗收要用修好後的 ROM 重跑
下一步:A4 完成 gallery → B5 完成重轉+重打包+重建+驗證 → master 刷新 docs/ 並 push → 用 `tools/verify_multimodal.py` 對最終 ROM 跑 A/B 驗收 → `FINAL_REPORT.md` → STATUS: DONE
最新產物:tools/nesimg.py(_ensure_blue)、tools/reconvert_all.py、verify/palette_fix/(beach 修正前後 preview)、tools/verify_multimodal.py、verify/multimodal/、src/game.c(ST_GALLERY)
預估剩餘:數小時(多回合)

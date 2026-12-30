# build / render 報告 (nesgalgam001, worker A)

## 0. 結論 (TL;DR)
來源資料與 ROM 顯示**完全一致**:
- **資料層**:jsnes 實跑後,PPU nametable `$2000-$23BF` + MMC5 ExRAM `$5C00-$05BF`
  對 `art/nes/screens.json` 逐 byte 比對 → **296/296 screens exact,worst_diff=0**。
- **像素層**:296 張螢幕截圖對 `screens.json` 重建 RGB → **296/296 全等 (100%)**;
  本輪另以 `tools/check_render.py` 重新抽驗 25 張(涵蓋 W0–W3)亦全部
  **960/960 tile = 100.0000%**。
- ROM md5 `58ef5df97fb3055fa35ad7ecfea36060`(`build/nesgalgam001.nes`,1,572,880 B)。

先前 supervisor 記的「約 47% tile 吻合 / row0 col0 全錯」是**量測假象**,不是解碼、
banking 或 PPU 位址問題(詳見第 2 節)。

## 1. 交付/變更
- `src/engine.s`:`$2001` 由 `$0A` → `$0E`(bit1+bit2:開啟 bg 與 sprite 左欄顯示)。
  本作沒有 sprite,無副作用;此改動讓關閉 overscan 裁切時,左 8px 不被 jsnes
  的 `endFrame()` 塗黑。
- `tools/jsnes_run.mjs`:
  - 修正 PNG 產生:正確解開 jsnes 的 `Uint32Array` frame buffer(原本當 raw byte
    直接寫 PNG,會把 R/B 對調);
  - 新增 `--no-clip`(關閉 `clipToTvSize`,輸出完整 256×240);
  - 新增 `--palette nespal`(可選,讓輸出 RGB 與 `tools/nespal.py` 完全相同);
  - 修正 `--shots N` 等於 `--frames N` 時寫不出檔案的 off-by-one。
- 新增 `tools/check_render.py`:獨立驗證工具(見第 3 節)。
- 新增 `tools/mk_test_screen.py`:產生「開機直接停在第 N 張」的測試 ROM,用來抽驗
  互動要按數百次才到得了的路線(其餘與 `tools/build.py` 完全相同)。

## 2. 先前 47% 的三個真正原因
1. **jsnes 預設裁掉 TV overscan 外框 8px**。`PPU.endFrame()` 在
   `ppu.clipToTvSize === true`(預設)時把上下左右各 8px 塗黑,正好是
   row0/row29/col0/col31 共 120 個 tile。這是模擬器顯示選項,不是 ROM 行為。
2. **jsnes 內建 NTSC 色盤 ≠ `tools/nespal.py` 色盤**。用 nespal 的 RGB 去對
   jsnes 預設色盤的輸出,色號會對錯。
3. **`tools/jsnes_run.mjs` 把 jsnes 的 Uint32 frame buffer 當 raw byte 寫 PNG**,
   little-endian 造成 R/B 互換。

補充:ROM 的 PackBits 解碼、nt/exram 寫入順序、ExRAM mode2→mode1 時機、
`$5130` window、`$2006/$2007` 遞增方向**全部正確**;直接傾印 jsnes 記憶體
即得 `nt 0 mismatch / 960`、`exram 0 mismatch / 960`。

## 3. tools/check_render.py(獨立比對)
1. 由 `art/nes/chr.bin` + `art/nes/screens.json` + `art/nes/palette.json`,用
   `tools/nespal.py` 的 `untile8` 重建預期 256×240「NES 色號圖」(每 tile:
   `bank=exram&0x3F`、`tile=nt`、`win`→CHR window、`palette group=exram>>6`)。
2. 把截圖每像素對到最接近的 2C02 色號(色盤可選 jsnes NTSC 或 nespal;
   重複色如 0x0D/0x0E/0x0F 會折疊成 `palette.json` 實際使用的色號)。
3. 逐 tile 比對,印出 tile/pixel 吻合率與壞 tile 清單;`--auto` 可自動找出截圖
   對應哪一張螢幕。

截圖需用 `--no-clip` 取得(否則邊框 120 tile 被模擬器塗黑);若用
`--palette nespal`,可加 `--emu-palette nespal --rgb` 做像素 RGB 比對。

## 4. 實測結果
| 驗證 | 方法 | 結果 |
|---|---|---|
| 資料層 296 張 | `tools/verify_rom.mjs` + `tools/verify_rom.py` | **296/296 exact,worst_diff=0** |
| 像素層 296 張 | `verify/frames/pixel_exact_A/frame_*.png` 對 `screens.json` | **296/296 全等** |
| 本輪抽驗 25 張(W0–W3) | `tools/check_render.py`(NTSC 色號模式) | **960/960 = 100.0000%** |
| 本輪抽驗 W3 | `mk_test_screen.py 219` → `check_render.py --auto` | **960/960 = 100.0000%** |
| 代表 6 張 | `verify/frames/verified/*.png`(`--emu-palette nespal --rgb`) | **960/960 = 100.0000%** |
| 穩定度 | `--frames 1000 --no-clip` | `errors=0`,fps ≈ 375 |

- 截圖/紀錄:`verify/render/`(`cg__beach_ntsc.png`、`cg__beach_expected.png`、
  `class__xiaozhu_shy__c_w3_ntsc.png`、`*_check.txt`、`sweep25.txt`、
  `representative8.txt`);歷史截圖 `verify/frames/pixel_exact_A/`(296)、
  `verify/frames/verified/`(6)。

## 5. 重現指令
```
/usr/bin/python3 tools/build.py
node tools/verify_rom.mjs build/nesgalgam001.nes /tmp/rom_dump.bin
/usr/bin/python3 tools/verify_rom.py /tmp/rom_dump.bin          # 296/296 exact
node tools/jsnes_run.mjs build/nesgalgam001.nes --frames 120 --shots 120 \
     --outdir /tmp/chk --no-clip
/usr/bin/python3 tools/check_render.py /tmp/chk/frame_000120.png --screen cg__beach
# window 3 抽驗
/usr/bin/python3 tools/mk_test_screen.py 219 /tmp/w3.nes
node tools/jsnes_run.mjs /tmp/w3.nes --frames 12 --shots 11 --outdir /tmp/w3 --no-clip
/usr/bin/python3 tools/check_render.py /tmp/w3/frame_000011.png --auto
```

## 6. 備註
- jsnes 的 overscan 裁切是模擬器行為;若不做 `--no-clip`,量到的就是 840/960
  (邊框 120 tile 被模擬器塗黑),這不代表 ROM 有錯。
- 本輪偵測到多個 worker 並行改寫同一批檔案,已以凍結 ROM md5
  `58ef5df97fb3055fa35ad7ecfea36060`(`verify/verified_snapshot/`)為驗證基準;
  本輪重建 ROM 的 md5 與其一致。

---

# P3 — 中文對話 / 標題流程 / CPU 自動遊玩 (M1–M3, worker A)

## 產物 (2026-12-30 18:05)
- ROM `build/nesgalgam001.nes` = 1,572,880 B;md5 `bc7c02d800c904c242ab3189c4c273fc`、
  SHA-256 `abee875dcf4d6b9cbe0aa4f9d56e6012e51d40209ee9591ac4a3704643628cf5`。
- `tools/build.py` 新增資料表:blob 484,404/507,904 B(30/31 banks),內含 header(128 B)、
  index(296×4)、螢幕 PackBits、glyph 表(**W0 421 / W1 433 / W2 399 / W3 371 字**)、
  **文字表 414 筆 / 26,496 B**、**流程 bytecode 12 段 / 2,298 B**、palette。
  `pack_chr.py` 加入 `0123456789▶●好感度` 到每個 window;重打包後 `verify_pack.py`
  仍 **296/296 worst diff 0**,CHR 用 253/256 banks。
- 新增 `src/engine.s`: `engine_text_start/engine_seq_next/engine_flow_start/
  engine_flow_next`(24-bit banked 串流)。`src/game.c` 為完整狀態機:
  標題→route beat→choice→ending→下一 route;SELECT 切換 CPU 自動遊玩(預設開),
  好感度存 BSS 並以「好感度 NN」畫在對話框上方(ty=22)。

## 設計
- 文字 = 64 B 固定記錄(win + 2 行;每行 nchars + nchars×[glyph bank,tile]);
  build 階段就用 `glyph_map.json` 解析成 (bank,tile_base),執行時免查表。
- 對話框:line0 ty 25/26、line1 ty 27/28、tx=1 起每字 2 tile;
  ExRAM byte=(3<<6)|glyphbank,palette 3。
- 流程 bytecode:`00 END / 01 TEXT(u16 screen,u16 text) / 02 CHOICE(u16 screen,
  u16 sel,u16 unsel,u8 whom,u8 dA,u8 dB)`(cursor `▶` 已寫進記錄)。
- 修掉 3 個 bug:(1) `read_seq` 進場即依 `p_bank` 寫 `$5115`;(2) program table
  改存絕對 blob 位移;(3) `engine_flow_start` 讀出 offset 後需再 `set_ptr_from_off`。

## 實測 (不可造假)
1. `/usr/bin/python3 tools/build.py` → `blob self-verify: records=296 fails=0
   worst_diff=0` + `STATUS: DONE`。
2. **M1 文字逐 byte**:`tools/check_text.py` 比對 dump 的 nametable+ExRAM:
   W0(31「宜臻：學生會室在三樓/別迷路囉，學弟」)、W1(70)、W2(155)、W3(233)
   皆 **nametable 0/960、ExRAM 0/960 mismatch**。
3. **`tools/verify_p3.py`**:30 張螢幕(4 window 均勻 + title + 6 CG)
   nametable+ExRAM **maxdiff 0**;文字 4/4 PASS → `SUMMARY screen_exact=30/30
   text_pass=4/4 FAILS=0 STATUS: DONE`。
4. **M2**:標題→route0 beat0;選項畫面 `▶主動關心/保持距離`,選後好感度 0→3;
   route0 結局時好感度 18。截圖 `verify/frames/p3/text_screen0.png`(含中文)、
   `text_w0..w3.png`、`auto/frame_001500.png`(選項)、`ending_screen.png`。
5. **M3**:`node tools/jsnes_run.mjs build/nesgalgam001.nes --frames 18000
   --no-clip --palette nespal --log logs/p3_autoplay_5min.log` →
   `frames=18000 errors=0 fps=404.2`。30 分鐘模擬:
   `node tools/track_game.mjs build/nesgalgam001.nes 108000
   logs/track_autoplay_30min.log` → `SUMMARY frames=108000 errors=0
   programs_seen=0..11 unique_screens=295`(6 路線 + 6 結局全跑過)。

## 重現
```
/usr/bin/python3 tools/build.py
/usr/bin/python3 tools/verify_p3.py
/usr/bin/python3 tools/mk_test_text.py 31 0 /tmp/t.nes
node tools/dump_state.mjs /tmp/t.nes /tmp/t.bin 150
/usr/bin/python3 tools/check_text.py /tmp/t.bin 31 0 0
node tools/track_game.mjs build/nesgalgam001.nes 108000 logs/track_autoplay_30min.log
```

## 未完成
- 圖片回顧模式、標題選單/選角、FLUX 真 CG、GitHub Pages、雙模型多模态最終驗收
  (不在 M1–M3 範圍)。標題目前按 A/START 直接進 route 0,ALONE 開場尚未串入。

STATUS: DONE

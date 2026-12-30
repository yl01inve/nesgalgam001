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

STATUS: DONE

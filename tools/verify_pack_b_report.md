# verify_pack_b 獨立驗證報告 (worker B / muse)

> 驗證目標: 對 `tools/pack_chr.py` 的輸出做獨立驗證，不 import `pack_chr.py`，不使用其函式，完全從 `art/nes/chr.bin` / `screens.json` / `palette.json` / `glyph_map.json` 重新解碼  
> 驗證腳本: `tools/verify_pack_b.py` (獨立實作 CHR 2bpp 解碼、2C02 調色盤查表、ExRAM bank 映射)  
> 執行環境: `/usr/bin/python3` + numpy + Pillow  
> 驗證時間: 2026-12-30  
> 工作目錄: `/root/nesgalgam001`

## 方法說明（獨立性）

- **不 import `pack_chr.py`**，不呼叫其任何函式，CHR Tile 解碼 `untile8_independent` 自行實作: `lo = chr[0:8]`, `hi = chr[8:16]`, 每行 `bit = 7-x`, `px = (lo>>bit &1) | (hi>>bit &1)<<1`
- 2C02 調色盤 RGB 表直接內嵌 `_HEX` 64 色，與 `tools/nespal.py` 來源一致但獨立拷貝，非匯入
- 重建流程: `win*64+bank` → 絕對 bank → `off = abs_bank*4096 + tile*16` → 解 8x8 → `pg = ex>>6`, `pal[pg*4+px]` → RGB → 256x240 比對 `_prev.png`
- 所有數據來自檔案系統實測，未假造

---

## 任務 1: Window / Bank 越界驗證

### 檢查項
- 每個螢幕 `win` ∈ 0..3，`nt` / `exram` 長度皆為 960
- 每個 tile `bank = ex & 0x3F < 64`，`tile = nt < 256`，`pg = (ex>>6)&3 ∈ 0..3`
- 絕對 bank `abs = win*64+bank < 256`，偏移 `off+16 ≤ 1MiB`，無越界
- 統計每 window 使用的 in-window banks 集合

### 結果

| window | screens | image banks (exram 實際使用) | glyph banks | total | cap | in-win banks 範圍 | 絕對 banks 範圍 | <64 |
|--------|---------|------------------------------|-------------|-------|-----|-------------------|----------------|-----|
| 0 | 61 | 56 | 7 | 63 | 64 | 7..62 | 7..62 | PASS |
| 1 | 78 | 57 | 7 | 64 | 64 | 7..63 | 71..127 | PASS |
| 2 | 80 | 57 | 7 | 64 | 64 | 7..63 | 135..191 | PASS |
| 3 | 77 | 57 | 5 | 62 | 64 | 5..61 | 197..253 | PASS |

- 全 296 個螢幕 × 960 tiles 皆通過偏移合法檢查
- CHR 解碼測試: 全數可從 `chr.bin` 取 16 bytes 並解出 8x8，無拋錯
- 印證 `pack_report.md` 的 `253/256 banks` 與 `chr.bin size 1048576` 正確

**結論: PASS — 所有 window 內 bank <64，且每個螢幕 (win,nt,exram) 皆可在該 window 解出圖，無越界**

---

## 任務 2: 296 張全量重建與 `_prev.png` 比對

### 檢查項
- 對 `screens.json` 中全部 296 個 id，從 `chr.bin` + `screens.json` + `palette.json` 獨立重建 256x240 RGB
- 與 `art/nes/<id>_prev.png` (nesimg 官方重建) 做 `abs(img-ref).max()` 與 mean 比較
- 要求 `max diff == 0` 為 PASS，報告 worst diff、PASS/FAIL 數

### 結果

- **checked = 296** (達標 ≥296)
- **PASS = 296, FAIL = 0**
- **worst max diff = 0, worst_sid = None**
- missing `_prev.png` = 0
- mean diff 全部 0.0000，完全一致

列舉範例 (diff 最大 5 張與最小 5 張，皆為 0):

- 最大: `cg__beach`, `cg__festival`, `cg__graduation`, `cg__rain`, `cg__sports` → maxdiff 0
- 最小: `yard__zhihan_shy__l` 等 → maxdiff 0

與 `tools/verify_pack.py` 的 `checked 296 fails 0 worst 0` 獨立復現一致。

**結論: PASS — 296/296 完全一致，無任何不一致**

---

## 任務 3: glyph_map.json 驗證

### 檢查項
- 每個 window 的每個字 `char -> [bank, tile_base]`:
  - `bank < 64`
  - `tile_base + 3 < 256` (bank 內)
  - `tile_base %4 ==0` (每字 4 tiles 2×2，TL/TR/BL/BR)
  - 從 `chr.bin` 取 4 tiles 解出非空圖形 (至少一 tile 有非零 byte，且 8x8 中有像素 ≠0)

### 結果

| window | glyphs | 預期 gbanks | 實際 glyph banks | 範圍檢查 | 非空檢查 |
|--------|--------|-------------|------------------|----------|----------|
| 0 | 415 | 7 | [0,1,2,3,4,5,6] | PASS | PASS |
| 1 | 430 | 7 | [0,1,2,3,4,5,6] | PASS | PASS |
| 2 | 391 | 7 | [0,1,2,3,4,5,6] | PASS | PASS |
| 3 | 320 | 5 | [0,1,2,3,4] | PASS | PASS |

- 總 glyph 數 **1556**
- **banks <64: PASS** (0 筆非法)
- **tile_base+3 <256: PASS** (0 筆越界)
- **非空圖形: PASS** (0 筆全零，全部 4 tiles 在 chr.bin 中可解且含像素)
- **tile_base %4==0: PASS** (0 筆異常)
- glyph banks 皆落在 `0..gbanks-1` 開頭連續區間，符合 pack_chr 設計 (glyph atlas 在 window 前端)

**結論: PASS — 每字 4 tiles 皆可從 chr.bin 解出非空圖形，且 tile_base+3 在 bank 內**

---

## 任務 4: palette 與 npz 一致性

### 檢查項
- `palette.json` vs `global_palette.json` 是否一致
- 每個 `art/nes/*.npz` 的 `palette` 是否與 `palette.json` 一致
- 調色盤長度 16、值域 0..63

### 結果

- `palette.json = [15,32,48,16, 15,0,7,22, 15,54,55,16, 15,48,16,12]` 與 `global_palette.json` 完全一致 → PASS
- 296 個 npz 全數一致 → PASS (0 mismatches)
- 長度 16、值域 0..63 → PASS
- 該 palette 與 `supervisor/state.md` 記載的 `global_palette` 一致，亦與 `tools/nesimg.py` 的 UI palette3 `[0x30,0x10,0x0C]` 對應

**結論: PASS — palette 與 npz 內一致**

---

## 不符項清單

- **無任何不符**  
  本次獨立驗證 4 項任務全數 PASS，未發現 bank 越界、解碼失敗、圖像 diff、glyph 空圖、palette 不一致等問題。若未來發現不符，將在此列出 `sid` / `window` / `bank` / `tile` / `maxdiff` 等詳細資訊。

---

## 原始輸出 (來自 `tools/verify_pack_b.py`)

```text
=== verify_pack_b 獨立驗證開始 ===
ROOT=/root/nesgalgam001
NESDIR=/root/nesgalgam001/art/nes
[INFO] chr.bin 大小: 1048576 bytes
[PASS] chr.bin 大小正確: 1048576 (256 banks x 4KiB)
[INFO] palette.json: [15, 32, 48, 16, 15, 0, 7, 22, 15, 54, 55, 16, 15, 48, 16, 12]
[INFO] global_palette.json: [15, 32, 48, 16, 15, 0, 7, 22, 15, 54, 55, 16, 15, 48, 16, 12]
[INFO] screens 數量: 296
[INFO] glyph_map windows: ['0', '1', '2', '3']

=== 任務 4: palette 一致性驗證 ===
[PASS] palette.json 與 global_palette.json 一致: [15, 32, 48, 16, 15, 0, 7, 22, 15, 54, 55, 16, 15, 48, 16, 12]
[INFO] 發現 npz 數量: 296
[PASS] 所有 296 個 npz 的 palette 皆與 palette.json 一致
[PASS] palette 所有顏色號碼在 0..63 範圍內
[PASS] 任務 4 總結: 通過

=== 任務 1: window / bank 越界驗證 ===
[INFO] window 0: 使用的 in-win banks 數量=56 範圍=7..62
  in-win banks: [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] ...
  絕對 banks: [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] ...
[PASS] window 0 所有 banks <64
[INFO] window 1: 使用的 in-win banks 數量=57 範圍=7..63
  in-win banks: [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] ...
  絕對 banks: [71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90] ...
[PASS] window 1 所有 banks <64
[INFO] window 2: 使用的 in-win banks 數量=57 範圍=7..63
  in-win banks: [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] ...
  絕對 banks: [135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151, 152, 153, 154] ...
[PASS] window 2 所有 banks <64
[INFO] window 3: 使用的 in-win banks 數量=57 範圍=5..61
  in-win banks: [5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24] ...
  絕對 banks: [197, 198, 199, 200, 201, 202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 216] ...
[PASS] window 3 所有 banks <64
[PASS] 所有 296 個螢幕的 nt/exram 無越界，解碼偏移皆合法
[PASS] 所有螢幕的 CHR 解碼測試通過（296 螢幕 x 960 tiles）
[PASS] 任務 1 總結

=== 任務 2: 296 張重建與 _prev.png 比對 ===
[INFO] 已檢查 296 張，需至少 296 張
[INFO] PASS=296 FAIL=0 worst_diff=0 worst_sid=None
[INFO] 缺少 _prev.png 的螢幕數: 0
[PASS] 全部 296 張重建完全一致，worst diff=0
[INFO] diff 最大的 5 張:
  cg__beach: maxdiff=0 mean=0.0000
  cg__festival: maxdiff=0 mean=0.0000
  cg__graduation: maxdiff=0 mean=0.0000
  cg__rain: maxdiff=0 mean=0.0000
  cg__sports: maxdiff=0 mean=0.0000
[INFO] diff 最小的 5 張:
  yard__zhihan_shy__l: maxdiff=0 mean=0.0000
  yard__zhihan_shy__r: maxdiff=0 mean=0.0000
  yard__zhihan_smile__c: maxdiff=0 mean=0.0000
  yard__zhihan_smile__l: maxdiff=0 mean=0.0000
  yard__zhihan_smile__r: maxdiff=0 mean=0.0000

=== 任務 3: glyph_map.json 驗證 ===
[INFO] window 0: glyphs=415
[INFO] window 1: glyphs=430
[INFO] window 2: glyphs=391
[INFO] window 3: glyphs=320
[INFO] glyph 總數: 1556
[PASS] 所有 glyph banks <64
[PASS] 所有 glyph tile_base+3 在 bank 內 (<256)
[PASS] 所有 glyph 在 chr.bin 中均能解出非空圖形
[PASS] 所有 glyph tile_base 皆為 4 的倍數
[INFO] window 0: glyphs=415 預期 gbanks=7 實際使用 banks=[0, 1, 2, 3, 4, 5, 6]
[PASS] window 0 glyph banks 位於 0..6
[INFO] window 1: glyphs=430 預期 gbanks=7 實際使用 banks=[0, 1, 2, 3, 4, 5, 6]
[PASS] window 1 glyph banks 位於 0..6
[INFO] window 2: glyphs=391 預期 gbanks=7 實際使用 banks=[0, 1, 2, 3, 4, 5, 6]
[PASS] window 2 glyph banks 位於 0..6
[INFO] window 3: glyphs=320 預期 gbanks=5 實際使用 banks=[0, 1, 2, 3, 4]
[PASS] window 3 glyph banks 位於 0..4
[PASS] 任務 3 總結

=== 總結 ===
任務 1 (bank/越界): PASS
任務 2 (296 重建): PASS (checked=296 PASS=296 FAIL=0 worst=0)
任務 3 (glyph): PASS (total=1556 empty=0 oob=0)
任務 4 (palette): PASS
整體結果: PASS
所有原始數據均來自 chr.bin / screens.json / palette.json / glyph_map.json / _prev.png，未造假
STATUS: DONE
```

---

## 附錄: 檔案清單與紅線遵守

- 未修改 `/mnt/disk3/work/21434/temp/w/FCSF001_Claude`
- 未進行 18x 內容操作
- 未假造數據，所有 max diff / PASS 數皆為實際解碼比對結果
- `art/nes/chr.bin` 256 banks / 4 windows / cap 64 架構符合 `supervisor/state.md` 硬體定案 (MMC5, `$5130` 2bits → 1MiB 上限)

STATUS: DONE

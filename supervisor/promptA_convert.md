你是 nesgalgam001 專案的美術/轉換工程師。工作目錄 /root/nesgalgam001。第一動必須是工具呼叫,全程繁體中文,不要問問題,自己做完。

任務:實作兩支可重用的 NES 圖片轉換工具,並用實測數據驗證。

## 背景(必讀)
- NES 全螢幕解析度 256×240。
- 本專案使用 MMC5 的 **ExRAM mode 1(extended attribute / 每 tile 可自選 CHR 4KB bank + palette)**。
  - 每個 8×8 tile 位置可以有「自己的 4 色 palette(從該螢幕的 4 組 BG palette 中選一組)」與「自己的 4KB CHR bank」。
  - 因此每螢幕最多可有 32×30=960 個位置、最多 1024 個 unique tile(4 個 4KB bank)。
  - BG palette:共 4 組,每組 = 1 個共用 backdrop 色 + 3 個可選色。index 0 永遠是 backdrop。
- 色盤只能用真實 2C02 的 64 色(已提供 `tools/nespal.py`,import RGB / USABLE / BACKDROP / tile8 / untile8)。**不得**用 palette 之外的顏色。
- 抖動:不要對動漫圖開全域 Floyd–Steinberg。用「自適應 Bayer 8×8」:以 5×5 局部亮度標準差當振幅遮罩,平坦色塊不抖、漸層才抖。

## 要做的檔案

### 1. `tools/nesimg.py`
提供:
```
convert(img, *, backdrop=0x0F, ui_palette=True, dither=True, max_banks=4) -> dict
```
- `img`:PIL Image,必須是 RGB 且 size==(256,240)。否則 raise。
- 回傳 dict:
  - `tiles`: list[bytes]  每個元素 16 bytes(用 nespal.tile8),**去重後**的 unique tile。
  - `nt`: bytes  長度 960,每個是 0..len(tiles)-1 的 tile 索引(列優先,30 列 × 32 行)。
  - `pos_pal`: bytes 長度 960,每格選中的 palette 編號 0..3。
  - `palette`: list[int] 長度 16(NES 色號),前 4 個是 palette0: [backdrop, c1,c2,c3];其後 palette1/2/3。
  - `metrics`: dict(見下)。

**演算法(順序不可反,attribute-aware 先解再量化)**:
1. 全圖統計:用 k-means++(numpy 自己刻,k=12)在縮樣本(RGB)上求 12 個代表色 → 各別 snap 到 USABLE 中最近的 NES 色 → 去重。得到影像色清單 L(不含 backdrop)。
2. 把 L 分組成 4 組、每組 3 色(對 12 色再跑 k-means k=4,或貪婪最小化同組內距差)。每組 = [backdrop] + 3 色 → palette0..3。
   - 若 `ui_palette=True`,**強制 palette3 = [backdrop, 0x30 白, 0x10 灰, 0x0C 淺藍]**(給對話文字用),其餘 3 組分掉 L(每組 3 色)。
   - 去重後不足 12 色就補最常用的備用 NES 色,務必每組 3 色。
3. 自適應 Bayer:
   - `sd = 5×5 局部亮度標準差`(亮度用 0.299R+0.587G+0.114B)
   - `amp = clip(sd/6, 0, 1)`;`target = src + BAYER8[y%8,x%8]*18*amp`(BAYER8 為 0..63 的標準 8×8 有序矩陣,先正規化到 -0.5..0.5 再乘)
4. 對每個 8×8 tile,在 palette0..3 中挑一組,使整格 64 像素「量化到該組 4 色後的加權平方誤差」最小(每格都要重新挑,不是固定)。量化 = 對 target 找 4 色中最近的(用 RGB 歐氏距離即可)。選中的 palette 寫進 pos_pal。
   - **注意**:palette 內 index0 是 backdrop(固定)。像素被量化到 backdrop 那個色時,index=0。
5. 產生 index 圖:每格每像素 = 0..3(對應所選 palette 的位置)。
6. 每 8×8 用 `tile8` 轉 16 bytes,去重 → tiles/nt。
7. `max_banks=4`:若 unique tiles > 1024 → 對誤差最大的格做 palette 降級重跑(或直接 raise 並在 metrics 記 `overflow=True`)。**不要偷偷超過**。

**metrics** 至少要有:
- `de00_mean`, `de00_p95`(CIEDE2000: sRGB→linear→XYZ(D65)→Lab,自己實作;對 source 與 reconstruct 全圖算)
- `flat_noise`:取 5×5 局部變異數最低 20% 的像素,算輸出亮度標準差
- `unique_tiles`, `raw_tiles`(=960 或去重前), `banks`(=ceil(unique/256)), `overflow`(bool)
- `palette`:16 色號

**CLI**:
```
/usr/bin/python3 tools/nesimg.py <input.png 或 dir> <outdir>
```
- 每張圖輸出 `<outdir>/<name>.npz`(keys: tiles(uint8 [N,16]), nt(uint16 [960],方便除錯), pos_pal(uint8 [960]), palette(uint8 [16]), metrics(json 字串))
- 另存 `<outdir>/<name>_prev.png`(用 palette 重建的回復圖,256×240 RGB)與 `<outdir>/<name>_4x.png`(nearest 4x)
- 印出每張圖一行 metrics。
- 用 `/usr/bin/python3`(有 numpy+PIL)。**不要**用系統 `python3`(Hermes venv 沒 numpy)。

### 2. `tools/verify_img.py`
獨立重跑驗證(不要 import convert 的結論,自己從 npz 重建):
- 斷言 img 尺寸、palette 每色都在 USABLE、nt 索引 < N、pos_pal<4
- 自己用 tile8/pos_pal/palette 重建 RGB,重算 ΔE00 mean/p95,與 npz 內 metrics 比對(容忍 <0.5)
- 印 `PASS`/`FAIL` 與數字。可 `python3 tools/verify_img.py <npz...>`

## 驗收(必須實測,不可造假)
1. 把 `/root/nesgalgam001/art/raw/` 底下任一 384×480 或 512×480 PNG **用 PIL LANCZOS 縮到 256×240** 後轉換(直接縮,不要先放大),存到 `/root/nesgalgam001/art/nes_test/`。
2. 另外自己畫一張測試圖(純色塊+漸層+圓形)驗證。
3. 跑 verify_img.py,全部 PASS。
4. 把實測數字寫進 `/root/nesgalgam001/tools/nesimg_report.md`(每張一行:檔名,ΔE00 mean/p95,unique tiles,banks,flat_noise,overflow)。
5. 最後在 nesimg_report.md 末行寫 `STATUS: DONE`。

紅線:只改 `/root/nesgalgam001/**`;不要動 `/mnt/disk3/work/21434/temp/w/FCSF001_Claude/**`;不要把 FCSF001 的資產放進本專案。

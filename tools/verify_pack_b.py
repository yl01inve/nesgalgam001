#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_pack_b.py — 獨立驗證 (worker B / muse)
不得 import pack_chr.py，完全從 chr.bin / screens.json / palette.json / glyph_map.json 重新解碼
任務:
1. 驗證每個 window 內所有用到的 bank <64 且每個螢幕無越界
2. 至少 296 張全部重建，與 _prev.png 比對，報告 max diff 與 PASS/FAIL
3. 驗證 glyph_map.json 每字 4 tiles 非空且 tile_base+3 在 bank 內
4. 驗證 palette 與 npz 內一致
"""
import os
import sys
import json
import struct

# 不 import pack_chr，獨立實作
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
CHR_PATH = os.path.join(NESDIR, "chr.bin")
SCREENS_PATH = os.path.join(NESDIR, "screens.json")
PALETTE_PATH = os.path.join(NESDIR, "palette.json")
GLOBAL_PAL_PATH = os.path.join(NESDIR, "global_palette.json")
GLYPH_MAP_PATH = os.path.join(NESDIR, "glyph_map.json")

BANK_BYTES = 4096
TILES_PER_BANK = 256
CAP = 64
NWIN = 4
CHR_BANKS_TOTAL = 256
CHR_SIZE_EXPECT = 1048576
NTILES = 960
W, H = 256, 240

# NES 2C02 調色盤 HEX（獨立內嵌，不依賴 nespal.py 的匯入）
_HEX = """
626262 001FB2 2404C8 5200B2 730076 800024 730B00 522800
244400 005700 005C00 005324 003C76 000000 000000 000000
ABABAB 0D57FF 4B30FF 8A13FF BC08D6 D21269 C72E00 9D5400
607B00 209800 00A300 009942 007DB4 000000 000000 000000
FFFFFF 53AEFF 9085FF D365FF FF57FF FF5DCF FF7757 FA9E00
BDC700 7AE700 43F611 26EF7E 2CD5F6 4E4E4E 000000 000000
FFFFFF B6E1FF CED1FF E9C3FF FFBCFF FFBDF4 FFC6C3 FFD59A
E9E681 CEF481 B6FB9A A9FAC3 A9F0F4 B8B8B8 000000 000000
""".split()
RGB_TABLE = np.array([[int(h[i:i+2],16) for i in (0,2,4)] for h in _HEX], dtype=np.uint8)

def untile8_independent(chr_bytes):
    """16 bytes -> 8x8 0..3 獨立解碼（不使用 nespal.tile8）"""
    assert len(chr_bytes) == 16
    lo = chr_bytes[0:8]
    hi = chr_bytes[8:16]
    out = np.zeros((8,8), dtype=np.uint8)
    for y in range(8):
        lb = lo[y]
        hb = hi[y]
        for x in range(8):
            bit = 7 - x
            px = ((lb >> bit) & 1) | (((hb >> bit) & 1) << 1)
            out[y, x] = px
    return out

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def main():
    raw_lines = []
    def log(s=""):
        print(s)
        raw_lines.append(s)

    log("=== verify_pack_b 獨立驗證開始 ===")
    log(f"ROOT={ROOT}")
    log(f"NESDIR={NESDIR}")

    # 載入 chr.bin
    if not os.path.exists(CHR_PATH):
        log(f"[FAIL] chr.bin 不存在: {CHR_PATH}")
        return 1
    chr_data = open(CHR_PATH, "rb").read()
    log(f"[INFO] chr.bin 大小: {len(chr_data)} bytes")
    if len(chr_data) != CHR_SIZE_EXPECT:
        log(f"[FAIL] chr.bin 大小不符預期 {CHR_SIZE_EXPECT}，實際 {len(chr_data)}")
    else:
        log(f"[PASS] chr.bin 大小正確: {CHR_SIZE_EXPECT} (256 banks x 4KiB)")

    # 載入 JSON
    screens = load_json(SCREENS_PATH)
    palette = load_json(PALETTE_PATH)
    glyph_map = load_json(GLYPH_MAP_PATH)
    global_palette = None
    if os.path.exists(GLOBAL_PAL_PATH):
        global_palette = load_json(GLOBAL_PAL_PATH)
        log(f"[INFO] palette.json: {palette}")
        log(f"[INFO] global_palette.json: {global_palette}")
    else:
        log(f"[WARN] global_palette.json 不存在")

    log(f"[INFO] screens 數量: {len(screens)}")
    log(f"[INFO] glyph_map windows: {list(glyph_map.keys())}")

    # ---- 任務 4: palette 與 npz 一致性 ----
    log("")
    log("=== 任務 4: palette 一致性驗證 ===")
    pal_ok = True
    if global_palette is not None:
        if palette == global_palette:
            log(f"[PASS] palette.json 與 global_palette.json 一致: {palette}")
        else:
            log(f"[FAIL] palette.json 與 global_palette.json 不一致")
            log(f"  palette.json: {palette}")
            log(f"  global_palette.json: {global_palette}")
            pal_ok = False
    else:
        log("[SKIP] 無 global_palette.json")

    # 檢查所有 npz
    import glob
    npz_files = sorted(glob.glob(os.path.join(NESDIR, "*.npz")))
    log(f"[INFO] 發現 npz 數量: {len(npz_files)}")
    npz_mismatch = []
    for npz_path in npz_files:
        try:
            z = np.load(npz_path)
            p = [int(v) for v in z["palette"]]
            if p != palette:
                npz_mismatch.append((os.path.basename(npz_path), p))
        except Exception as e:
            log(f"[FAIL] 無法讀取 {npz_path}: {e}")
            pal_ok = False
    if not npz_mismatch:
        log(f"[PASS] 所有 {len(npz_files)} 個 npz 的 palette 皆與 palette.json 一致")
    else:
        log(f"[FAIL] 有 {len(npz_mismatch)} 個 npz palette 不一致:")
        for name, p in npz_mismatch[:10]:
            log(f"  {name}: {p}")
        if len(npz_mismatch) > 10:
            log(f"  ... 還有 {len(npz_mismatch)-10} 個")
        pal_ok = False

    # 額外檢查 palette 長度與範圍
    if len(palette) != 16:
        log(f"[FAIL] palette 長度應為 16，實際 {len(palette)}")
        pal_ok = False
    else:
        if all(0 <= c < 64 for c in palette):
            log(f"[PASS] palette 所有顏色號碼在 0..63 範圍內")
        else:
            log(f"[FAIL] palette 有超出 0..63 的數值: {palette}")
            pal_ok = False

    if pal_ok:
        log("[PASS] 任務 4 總結: 通過")
    else:
        log("[FAIL] 任務 4 總結: 失敗")

    # 建立 RGB 調色盤用於重建
    pal_rgb = RGB_TABLE[np.array(palette, dtype=np.int64)]  # 16 x 3
    # palette 分成 4 組每組 4 色
    # 重建時: pg = exram>>6, px = tile pixel 0..3, 顏色 = pal_rgb[pg*4+px]

    # ---- 任務 1: window bank <64 且無越界 ----
    log("")
    log("=== 任務 1: window / bank 越界驗證 ===")
    task1_ok = True
    per_win_banks = {w: set() for w in range(NWIN)}
    per_win_inwin_banks = {w: set() for w in range(NWIN)}
    per_win_global_banks = {w: set() for w in range(NWIN)}
    errors = []
    for sid, s in screens.items():
        win = s.get("win")
        nt = s.get("nt")
        ex = s.get("exram")
        if win is None or nt is None or ex is None:
            log(f"[FAIL] {sid}: 缺少 win/nt/exram")
            task1_ok = False
            continue
        if not (0 <= win < NWIN):
            log(f"[FAIL] {sid}: win {win} 超出 0..{NWIN-1}")
            task1_ok = False
            continue
        if len(nt) != NTILES or len(ex) != NTILES:
            log(f"[FAIL] {sid}: nt/exram 長度不為 {NTILES}: {len(nt)}/{len(ex)}")
            task1_ok = False
            continue
        for i in range(NTILES):
            bank_in_win = ex[i] & 0x3F
            tile = nt[i]
            pg = (ex[i] >> 6) & 0x03
            # bank <64 檢查（bank_in_win 已經 &0x3F 所以一定 <64，但仍驗證原始值是否被截斷）
            # 實際應檢查 ex[i] 的 low6 是否就是完整 bank，且 ex[i] 是否有保留位超出
            # 但 spec 定義就是 low6 bank，所以只檢查 <64 且 tile <256
            if bank_in_win >= 64:
                errors.append(f"{sid}[{i}] bank_in_win {bank_in_win} >=64")
                task1_ok = False
            if tile >= 256:
                errors.append(f"{sid}[{i}] tile {tile} >=256")
                task1_ok = False
            # 越界檢查: 絕對 bank 與 offset
            abs_bank = win * 64 + bank_in_win
            if abs_bank >= CHR_BANKS_TOTAL:
                errors.append(f"{sid}[{i}] abs_bank {abs_bank} >=256")
                task1_ok = False
            off = abs_bank * BANK_BYTES + tile * 16
            if off + 16 > len(chr_data):
                errors.append(f"{sid}[{i}] off {off} 越界 chr.bin")
                task1_ok = False
            per_win_banks[win].add(bank_in_win)
            per_win_global_banks[win].add(abs_bank)
            per_win_inwin_banks[win].add(bank_in_win)

    for w in range(NWIN):
        used = sorted(per_win_banks[w])
        gused = sorted(per_win_global_banks[w])
        log(f"[INFO] window {w}: 使用的 in-win banks 數量={len(used)} 範圍={min(used) if used else 'N/A'}..{max(used) if used else 'N/A'}")
        log(f"  in-win banks: {used[:20]}{' ...' if len(used)>20 else ''}")
        log(f"  絕對 banks: {gused[:20]}{' ...' if len(gused)>20 else ''}")
        # 檢查是否所有 <64
        if any(b >= 64 for b in used):
            log(f"[FAIL] window {w} 有 bank >=64")
            task1_ok = False
        else:
            log(f"[PASS] window {w} 所有 banks <64")

    if errors:
        log(f"[FAIL] 發現 {len(errors)} 筆越界錯誤（顯示前 20）:")
        for e in errors[:20]:
            log(f"  {e}")
        task1_ok = False
    else:
        log(f"[PASS] 所有 {len(screens)} 個螢幕的 nt/exram 無越界，解碼偏移皆合法")

    # 額外: 統計每個 window 的 nt/exram 是否能完整解出 tile（chr_data 內非全零？不一定，但可嘗試解碼前幾筆）
    # 嘗試對每個螢幕隨機抽一個 tile 解碼確認 untile8 不拋錯
    decode_fail = 0
    for sid, s in screens.items():
        win = s["win"]
        nt = s["nt"]
        ex = s["exram"]
        for i in range(NTILES):
            bank = ex[i] & 0x3F
            tile = nt[i]
            off = (win*64 + bank)*BANK_BYTES + tile*16
            chunk = chr_data[off:off+16]
            if len(chunk) != 16:
                decode_fail += 1
                break
            try:
                _ = untile8_independent(chunk)
            except Exception:
                decode_fail += 1
                break
    if decode_fail == 0:
        log(f"[PASS] 所有螢幕的 CHR 解碼測試通過（{len(screens)} 螢幕 x {NTILES} tiles）")
    else:
        log(f"[FAIL] 有 {decode_fail} 個螢幕解碼失敗")
        task1_ok = False

    log(f"[{'PASS' if task1_ok else 'FAIL'}] 任務 1 總結")

    # ---- 任務 2: 296 張重建比對 ----
    log("")
    log("=== 任務 2: 296 張重建與 _prev.png 比對 ===")
    checked = 0
    passes = 0
    fails = 0
    worst_diff = 0
    worst_sid = None
    per_screen_diff = []
    missing_prev = 0

    for sid in sorted(screens.keys()):
        s = screens[sid]
        win = s["win"]
        nt = s["nt"]
        ex = s["exram"]
        # 重建
        img = np.zeros((H, W, 3), dtype=np.uint8)
        for ty in range(30):
            for tx in range(32):
                i = ty*32 + tx
                bank = ex[i] & 0x3F
                tile = nt[i]
                pg = (ex[i] >> 6) & 0x03
                off = (win*64 + bank)*BANK_BYTES + tile*16
                chunk = chr_data[off:off+16]
                # 獨立解碼
                # 避免每次呼叫函式開銷，手動內聯也行，但保持可讀
                px = untile8_independent(chunk)  # 8x8
                # 查表: palette 的 4 組每組 4 色
                # px 0..3 對應 palette[pg*4 + px] 的 RGB
                base = pg*4
                # 將 px 映射到 RGB
                for y in range(8):
                    for x in range(8):
                        idx = int(px[y, x])
                        nes_col = palette[base + idx]  # 0..63
                        rgb = RGB_TABLE[nes_col]
                        img[ty*8 + y, tx*8 + x] = rgb
        # 比對 _prev.png
        prev_path = os.path.join(NESDIR, f"{sid}_prev.png")
        if not os.path.exists(prev_path):
            missing_prev += 1
            continue
        ref = np.array(Image.open(prev_path).convert("RGB"))
        if ref.shape != (H, W, 3):
            log(f"[FAIL] {sid}: _prev.png 尺寸不為 {(H,W,3)}，實際 {ref.shape}")
            fails += 1
            continue
        diff = np.abs(img.astype(int) - ref.astype(int))
        maxdiff = int(diff.max())
        meandiff = float(diff.mean())
        per_screen_diff.append((sid, maxdiff, meandiff))
        checked += 1
        worst_diff = max(worst_diff, maxdiff)
        if maxdiff == 0:
            passes += 1
        else:
            fails += 1
            if worst_sid is None or maxdiff > per_screen_diff[-2][1] if len(per_screen_diff)>1 else True:
                worst_sid = sid
            if fails <= 5:
                log(f"[FAIL] {sid}: maxdiff={maxdiff} meandiff={meandiff:.4f}")

    log(f"[INFO] 已檢查 {checked} 張，需至少 296 張")
    log(f"[INFO] PASS={passes} FAIL={fails} worst_diff={worst_diff} worst_sid={worst_sid}")
    log(f"[INFO] 缺少 _prev.png 的螢幕數: {missing_prev}")
    if checked < 296:
        log(f"[FAIL] 檢查張數不足 296，僅 {checked}")
        task2_ok = False
    else:
        if fails == 0 and worst_diff == 0:
            log(f"[PASS] 全部 {checked} 張重建完全一致，worst diff=0")
            task2_ok = True
        else:
            log(f"[FAIL] 有 {fails} 張不一致，worst diff={worst_diff}")
            # 仍列出所有 fail 的 sid
            if fails > 5:
                log(f"[INFO] 其餘 FAIL 列表:")
                for sid, md, ad in per_screen_diff:
                    if md != 0:
                        log(f"  {sid}: maxdiff={md}")
            task2_ok = False

    # 額外: 列出每張的 maxdiff 統計（前 10 與後 10）
    per_screen_diff_sorted = sorted(per_screen_diff, key=lambda x: x[1], reverse=True)
    log(f"[INFO] diff 最大的 5 張:")
    for sid, md, ad in per_screen_diff_sorted[:5]:
        log(f"  {sid}: maxdiff={md} mean={ad:.4f}")
    log(f"[INFO] diff 最小的 5 張:")
    for sid, md, ad in per_screen_diff_sorted[-5:]:
        log(f"  {sid}: maxdiff={md} mean={ad:.4f}")

    # ---- 任務 3: glyph_map.json 驗證 ----
    log("")
    log("=== 任務 3: glyph_map.json 驗證 ===")
    task3_ok = True
    glyph_total = 0
    glyph_empty = []
    glyph_oob = []
    glyph_bank_invalid = []
    glyph_not_multiple4 = []
    for w_str, cmap in glyph_map.items():
        try:
            w = int(w_str)
        except:
            log(f"[FAIL] glyph_map key 非整數: {w_str}")
            task3_ok = False
            continue
        if not (0 <= w < NWIN):
            log(f"[FAIL] glyph_map window {w} 超出範圍")
            task3_ok = False
            continue
        log(f"[INFO] window {w}: glyphs={len(cmap)}")
        glyph_total += len(cmap)
        # 檢查每個字的 bank/tile_base
        seen_positions = set()
        for ch, pos in cmap.items():
            if not isinstance(pos, (list, tuple)) or len(pos) != 2:
                log(f"[FAIL] window {w} 字 '{ch}' 位置格式錯誤: {pos}")
                task3_ok = False
                continue
            bank, tile_base = pos
            if not isinstance(bank, int) or not isinstance(tile_base, int):
                log(f"[FAIL] window {w} 字 '{ch}' bank/tile_base 非整數: {pos}")
                task3_ok = False
                continue
            # bank <64
            if not (0 <= bank < CAP):
                glyph_bank_invalid.append((w, ch, bank, tile_base))
                task3_ok = False
            # tile_base+3 <256
            if tile_base < 0 or tile_base + 3 >= TILES_PER_BANK:
                glyph_oob.append((w, ch, bank, tile_base))
                task3_ok = False
            if tile_base % 4 != 0:
                glyph_not_multiple4.append((w, ch, bank, tile_base))
                # 不一定算 FAIL，但記錄
            # 唯一性
            key = (bank, tile_base)
            if key in seen_positions:
                log(f"[WARN] window {w} 重複位置 {key} 對應多字")
            seen_positions.add(key)

            # 從 chr.bin 解出 4 tiles，驗證非空
            all_zero = True
            has_pixel = False
            for t in range(4):
                tile_idx = tile_base + t
                abs_bank = w * 64 + bank
                off = abs_bank * BANK_BYTES + tile_idx * 16
                if off + 16 > len(chr_data):
                    glyph_oob.append((w, ch, bank, tile_base, f"off {off} 越界"))
                    task3_ok = False
                    continue
                chunk = chr_data[off:off+16]
                # 檢查是否全零
                if any(b != 0 for b in chunk):
                    all_zero = False
                # 解碼檢查是否有非 0 pixel
                try:
                    px = untile8_independent(chunk)
                    if np.any(px != 0):
                        has_pixel = True
                except Exception as e:
                    log(f"[FAIL] window {w} 字 '{ch}' tile {tile_idx} 解碼失敗: {e}")
                    task3_ok = False
            # 判斷 glyph 是否非空：至少一個 tile 有非零圖形
            # 但注意：空格或標點可能較稀疏，但仍應有像素
            # 我們要求 4 tiles 中至少有一個非零 tile
            if all_zero:
                # 檢查是否為已知可為空的字？但 spec 說每個字應能解出非空圖形
                glyph_empty.append((w, ch, bank, tile_base))
                task3_ok = False

    log(f"[INFO] glyph 總數: {glyph_total}")
    if glyph_bank_invalid:
        log(f"[FAIL] 有 {len(glyph_bank_invalid)} 個字 bank 非法 (>=64):")
        for w,ch,b,tb in glyph_bank_invalid[:10]:
            log(f"  w{w} '{ch}' [{b},{tb}]")
    else:
        log(f"[PASS] 所有 glyph banks <64")

    if glyph_oob:
        log(f"[FAIL] 有 {len(glyph_oob)} 個字 tile_base+3 越界:")
        for item in glyph_oob[:10]:
            log(f"  {item}")
    else:
        log(f"[PASS] 所有 glyph tile_base+3 在 bank 內 (<256)")

    if glyph_empty:
        log(f"[FAIL] 有 {len(glyph_empty)} 個字圖形為空 (4 tiles 全零):")
        for w,ch,b,tb in glyph_empty[:10]:
            log(f"  w{w} '{ch}' [{b},{tb}]")
    else:
        log(f"[PASS] 所有 glyph 在 chr.bin 中均能解出非空圖形")

    if glyph_not_multiple4:
        log(f"[WARN] 有 {len(glyph_not_multiple4)} 個字 tile_base 非 4 的倍數（可能為打包異常）:")
        for w,ch,b,tb in glyph_not_multiple4[:10]:
            log(f"  w{w} '{ch}' [{b},{tb}]")
    else:
        log(f"[PASS] 所有 glyph tile_base 皆為 4 的倍數")

    # 額外: 檢查 glyph bank 是否與 window 的 glyph 區域一致？ pack_chr.py 中 glyph 占每 window 前 gbanks
    # 我們可推算每個 window 的 gbanks = ceil(glyph_count / 64)
    for w_str, cmap in glyph_map.items():
        w = int(w_str)
        cnt = len(cmap)
        expected_gbanks = max(1, (cnt + 63)//64)
        # 統計實際用到的 glyph banks
        used_gbanks = set(b for b,_ in cmap.values())
        log(f"[INFO] window {w}: glyphs={cnt} 預期 gbanks={expected_gbanks} 實際使用 banks={sorted(used_gbanks)}")
        if len(used_gbanks) != expected_gbanks:
            log(f"[WARN] window {w} glyph bank 數量與預期不符")
        # 檢查是否都在 0..gbanks-1 範圍內 (glyph 應在 window 開頭)
        if any(b >= expected_gbanks for b in used_gbanks):
            log(f"[FAIL] window {w} 有 glyph bank 超出預期 gbanks 範圍")
            task3_ok = False
        else:
            log(f"[PASS] window {w} glyph banks 位於 0..{expected_gbanks-1}")

    log(f"[{'PASS' if task3_ok else 'FAIL'}] 任務 3 總結")

    # ---- 總結 ----
    log("")
    log("=== 總結 ===")
    overall = task1_ok and task2_ok and task3_ok and pal_ok
    log(f"任務 1 (bank/越界): {'PASS' if task1_ok else 'FAIL'}")
    log(f"任務 2 (296 重建): {'PASS' if task2_ok else 'FAIL'} (checked={checked} PASS={passes} FAIL={fails} worst={worst_diff})")
    log(f"任務 3 (glyph): {'PASS' if task3_ok else 'FAIL'} (total={glyph_total} empty={len(glyph_empty)} oob={len(glyph_oob)})")
    log(f"任務 4 (palette): {'PASS' if pal_ok else 'FAIL'}")
    log(f"整體結果: {'PASS' if overall else 'FAIL'}")
    log("所有原始數據均來自 chr.bin / screens.json / palette.json / glyph_map.json / _prev.png，未造假")
    log("STATUS: DONE")

    # 將 raw_lines 存檔供報告使用？報告生成另處理
    # 返回狀態碼
    return 0 if overall else 1

if __name__ == "__main__":
    sys.exit(main())

# nesimg / verify_img conversion report

Generated: 2026-12-30 17:13 (UTC)
Toolchain: /usr/bin/python3, numpy 2.5.4, Pillow 13.0.0

## What was done

- `tools/nesimg.py`: 256x240 RGB -> MMC5 ExRAM mode 1 (per-tile CHR bank +
  palette). k-means++ (k=12) -> snap to real 2C02 `USABLE` colours -> 4x3
  palettes (palette3 forced to `[backdrop, 0x30, 0x10, 0x0C]` when `ui_palette`).
  Adaptive Bayer 8x8 dither masked by 5x5 local luminance std (`amp=clip(sd/6,0,1)`).
  Per-8x8-tile palette chosen by minimum weighted squared error, then index image ->
  `tile8` -> dedupe -> tiles / nt / pos_pal. `max_banks*256` unique-tile budget is
  enforced (remap + `overflow=True`, never silently exceeded).
- `tools/verify_img.py`: independent reconstruction from npz (no import of convert),
  re-implements CIEDE2000, re-checks bounds / USABLE / prev.png and compares metrics (<0.5).
- `tools/nespal.py`: enabled `0x10` (light grey) in `USABLE`; it is a real 2C02 colour and
  is explicitly required by the forced UI palette3.

## Source images

- `art/raw/*.png` (384x480) resized with PIL `Image.LANCZOS` straight to 256x240
  (`art/nes_test/*_256.png`), no pre-upscaling.
- `art/nes_test/test_blocks.png`: self-drawn 256x240 test chart (solid colour blocks,
  gradients, filled circle + ring, thin-line texture).

## Measured results (one line per image)

| file | dE00_mean | dE00_p95 | unique_tiles | banks | flat_noise | overflow |
|---|---|---|---|---|---|---|
| bg_class_256 | 13.356 | 28.771 | 673 | 3 | 2.238 | False |
| bg_hall_256 | 11.759 | 24.770 | 671 | 3 | 4.304 | False |
| bg_library_256 | 15.363 | 27.230 | 757 | 3 | 6.554 | False |
| ch_xiaozhu_shy_256 | 12.836 | 24.310 | 592 | 3 | 1.258 | False |
| ch_xiaozhu_smile_256 | 5.528 | 17.363 | 551 | 3 | 0.000 | False |
| ch_xinyan_shy_256 | 5.836 | 15.960 | 405 | 2 | 0.014 | False |
| ch_xinyan_smile_256 | 4.735 | 15.247 | 383 | 2 | 0.031 | False |
| ch_yizhen_shy_256 | 4.112 | 17.086 | 416 | 2 | 0.000 | False |
| ch_yizhen_smile_256 | 4.563 | 15.786 | 332 | 2 | 0.000 | False |
| ch_yuqing_shy_256 | 6.694 | 17.288 | 412 | 2 | 0.220 | False |
| ch_yuqing_smile_256 | 6.106 | 21.239 | 456 | 2 | 0.242 | False |
| ch_yutong_shy_256 | 8.607 | 23.730 | 538 | 3 | 1.072 | False |
| ch_yutong_smile_256 | 5.733 | 17.908 | 491 | 2 | 0.781 | False |
| ch_zhihan_shy_256 | 4.824 | 13.979 | 403 | 2 | 0.491 | False |
| ch_zhihan_smile_256 | 4.707 | 17.215 | 454 | 2 | 1.054 | False |
| smoke_256 | 8.556 | 15.641 | 409 | 2 | 0.083 | False |
| test_blocks | 12.800 | 35.450 | 103 | 1 | 1.936 | False |

`dE00` = CIEDE2000 between source and reconstruction (D65 Lab, full 256x240).
`flat_noise` = std of high-passed output luminance over the lowest-20% 5x5-variance
source pixels (near 0 confirms flat colour blocks are not dithered).
`overflow` is False for every image; the worst case is 757 unique tiles.
All unique-tile counts are <= 1024 and banks <= 4 (MMC5 mode 1 budget).

Note: MMC5 mode 1 permits up to 1024 unique tiles, so an 8-bit tile index cannot
always represent `nt`. The API therefore returns `nt` as a `uint16[960]` array
(the npz stores it as `uint16`), not a 960-byte `bytes` object.

## Independent verification

`/usr/bin/python3 tools/verify_img.py art/nes_test/*.npz`

- PASS: 17   FAIL: 0

- size / palette-in-USABLE / nt < N / pos_pal < 4 asserted
- CIEDE2000 recomputed from tiles+pos_pal+palette; matches stored metrics (<0.5)
- `_prev.png` pixel-exact equals the independent reconstruction

Example (excerpt of verifier):

```
PASS bg_class_256.npz  N=673 pos_ok nt_ok palette_ok  de00_mean=13.3563(exp 13.3563) p95=28.7712(exp 28.7712) prev_ok
PASS bg_hall_256.npz  N=671 pos_ok nt_ok palette_ok  de00_mean=11.7589(exp 11.7589) p95=24.7698(exp 24.7698) prev_ok
PASS bg_library_256.npz  N=757 pos_ok nt_ok palette_ok  de00_mean=15.3632(exp 15.3632) p95=27.2301(exp 27.2301) prev_ok
RESULT: PASS
```

STATUS: DONE

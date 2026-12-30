# 美術流程

現行遊戲素材的作法。**路線尚未定案**（見 [OPEN_QUESTIONS](OPEN_QUESTIONS.md)）。

## 模型

| 用途 | 模型 | 來源 |
|---|---|---|
| 立繪、舞台、過場、角色動作 | Animagine XL 4.0 | ModelScope `cagliostrolab/animagine-xl-4.0` |
| 姿勢控制 | ControlNet union SDXL（`control_mode=0` 為 openpose） | ModelScope `AI-ModelScope/controlnet-union-sdxl-1.0` |
| 閉眼 / 張嘴 | 同模型 inpainting | |
| 去背 | isnet-anime（rembg） | |

## 工作目錄

模型與中間產物**放在倉庫外**。以下假設 `R`=倉庫路徑、`W`=工作目錄：

```bash
source $W/env.sh                      # 由 tools/setup_env.sh $W --art 產生
cd $W
python3 $R/tools/fetch_models.py sdxl # model/ cn/
```

## A. 立繪、舞台、過場

```bash
cd $W
PYTHONPATH=$R/tools python3 $R/tools/art_jobs.py 2          # jobs0.json jobs1.json（提示詞在 art_jobs.py）
ART_MODEL=model ART_OUT=art_raw python3 $R/tools/art_gen.py jobs0.json   # PyTorch BF16；另一路跑 jobs1.json
python3 $R/tools/matte.py art_cut art_raw/p_*.png          # 立繪去背（首次會下載 isnet-anime）
ART_MODEL=model PYTHONPATH=$R/tools python3 $R/tools/art_variants.py art_raw art_cut 0 1   # 閉眼/張嘴
# 挑定 seed 後編輯 $R/tools/art_config.py（PORTRAIT_SEED、FACE、CARD_CROP、舞台與結局檔名）
python3 $R/tools/prep_art.py art_raw art_cut               # 寫入 $R/art/
```

`art_raw/`：`p_<角色>_<seed>.png`、`st_*`、`ev_*`、`end_<角色>_<seed>.png`。`art_cut/`：同名去背 PNG，加 `_closed`、`_open`。
`prep_art.py` 會覆寫 `art/` 內同名檔；只重做一部分時，沒重做的原始圖要另外保留，否則會顯示 missing（不會刪既有檔）。

立繪在遊戲中是 **96×160**（約原圖的 1/40 像素），由 `build.py` 裁切縮小後用 `nesimg.quantize` 轉換（卡片兩組調色盤，第二組固定膚色）。

## B. 角色動作

```bash
cd $W
PYTHONPATH=$R/tools python3 $R/tools/ov_convert.py model cn ovm        # 轉 OpenVINO（含 INT8）
PYTHONPATH=$R/tools python3 $R/tools/sprite_gen.py --shard 0 2         # -> art_sprites_raw/；另一路 --shard 1 2
python3 $R/tools/prep_sprites.py art_sprites_raw                        # 去背、半尺寸寫入 $R/art/sprites/
cd $R && python3 tools/build.py                                         # fighter_art 轉成 sprite
```

以上指令由開發時的用法整理而成，**沒有在全新環境完整跑過生圖流程**。

`fighter_art.py` 的步驟：材質分類（黑/主色/膚/灰/白）→ cel 陰影抖色 → 超寬列收窄 → 兵器合成（程式畫；手指蓋住握柄；向後的刀身放身後）→ sprite 排版（每列最佳化、身體 ≤20、兵器 ≤5）→ 量受擊框與刃部框。

逐角色參數在 `LOOK`（主色、色相範圍、身高倍率）。壞圖替代表 `STAND_IN`（見 [HOWTO](HOWTO.md) 的陷阱）。

快取：`.fighters.pkl`（依素材與 `fighter_art/sprites/sprite_gen` 內容失效）、`.qcache/`（量化結果）。懷疑快取舊了就刪掉。

## C. 轉換器（`tools/nesimg.py`）

OKLab 最近色、4 組背景調色盤以分群最佳化（多次嘗試取最佳）、高解析抽線稿後再縮圖。`fixed=` 可指定調色盤；`white=` 保留文字用白色。

## D. 字型

Fusion Pixel 12px（OFL）。倉庫只放用到的字（`art/font/`）。加新字：`python3 tools/subset_font.py 完整字型.bdf`。

## 轉 FC 的經驗

| 觀察 | 說明 |
|---|---|
| 原圖好看 ≠ 轉完好看 | 線條粗細與色塊大小比細節重要 |
| 細節多的圖縮小後變雜點 | 立繪長寬縮約 6.3 倍 |
| 調色盤要能在交界共存 | 【實驗四，未採用】兩組調色盤都放膚色可消除 8×8 色塊 |
| 自動挑色偏重亮度 | 【實驗四，未採用、使用者未評價】衣服色相會跑掉；手動指定每角色配色有改善 |
| 深色衣服容易糊成剪影 | 需要保留少量灰點或提高亮度 |
| 網點 | 要在轉換器做（模型畫的細點縮小後消失）；臉不要套；對圖塊數影響很小 |
| 戰鬥小人 | 88px、每組 3 色，網點容易變雜訊 |
| 角色設計 | 應先照硬體限制設計：剪影清楚、大色塊、少飄帶 |

## 幻肢檢查（遊戲動作圖）

一次最多看 4 張大圖（同姿勢 4 個種子），不要用縮圖拼表。檢查：頭 1、手 2、腳 2；關節方向；多餘物件；握兵器的手清楚；服裝髮型一致。手指數目不列入。漏判率未知。

## 生圖參數速查

| 情況 | 參數 |
|---|---|
| Animagine 傳統 | 16–24 步，CFG 5.5，Euler |
| Animagine + LCM-LoRA | 8 步，**CFG 2.0**（1.0 會糊） |
| Animagine + Lightning LoRA | 8 步，trailing，**CFG 2.0**（官方建議 0 在此模型上糊） |
| 提示詞 | CLIP 上限 77 token；超過要分段編碼。`(詞:1.2)` 加權需自行解析 |
| SD1.5（已否決，紀錄用） | 見 experiments |

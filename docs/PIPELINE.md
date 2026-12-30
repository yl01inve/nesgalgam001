# 立繪生成與 FC 轉換流程（給接手的 agent）

**標準方法：C 法。** 今後所有 FC 立繪都用它。細節與比較見 `EXPERIMENTS.md`（實驗十二，列 C）。

## 1. 使用者決定（不可違反）

- **生圖模型：FLUX.2-klein-4B（OpenVINO 版）**。使用者放在 `人工實驗/FLUX.2-klein-4B-ov`，本機路徑，**不進 git**（16 GB）。
- **只用 CPU**。生圖很花時間：能用裁切與轉換解決的，不要再生圖。
- 使用者看過的 `FLUX.2-klein-4B 96x160 佳`（見 `README.md`）。
- 使用者認可**放大頭部**。
- 使用者指出**角色配色太接近**，例如戴面罩的影丸（紫衣、紫頭巾、紫圍巾、深紫面罩幾乎同色）。之後生圖要避開。

## 2. 生圖參數（本次採用）

- 腳本：`experiments/flux/gen.py`。
- 執行：`OVFlux2KleinPipeline.from_pretrained(M, compile=True, ov_config={'CACHE_DIR': '', 'INFERENCE_NUM_THREADS': 40})`。
- `num_inference_steps=4`，`guidance_scale=1.0`，`torch.Generator('cpu').manual_seed(seed)`。
- 尺寸：**384×640**。每張約 10 秒。
- 種子：本次八角色都用 **44**（規格版原圖，`fcspec` 任務）。
- `CACHE_DIR` 必須是空字串。設成快取目錄會讓第二次載入後的輸出變成橫條亂碼。
- 環境：另建 venv，`optimum-intel 2.4.1`、`openvino 2026.5.1`、`diffusers 0.43.0`、`torch 2.15 cpu`。

### 提示詞規則

- 結構：`[角色外觀] + 胸像特寫、臉很大佔畫面一半、斜角構圖 + 動作與眼神 + 畫風（90 年代格鬥遊戲立繪、粗黑輪廓線、賽璐璐平塗、白色背景）`。
- 規格寫進提示詞沒有用。FLUX 不會固定色數，也不會守「不超過十色」。規格由轉換端負責。
- **避色**：
  - 同一角色內，衣服、頭巾、面罩、圍巾不要同一色系。
  - 角色之間主色要分開（例如影丸的紫與雷克斯的黃褐、雪乃的淺藍與林小鈴的藍）。
  - 深色面罩、深色衣服要與背景分開，用中間色或另一色相。

## 3. C 法：轉換（本次實際參數）

腳本：`experiments/flux/fsface.py`，模式 `tight`（**不要用 `tight_flat`**，那是 D 法）。

1. **裁切放大頭部**：`crop((64, 0, 320, 427))`，比例 0.6，取 384×640 原圖的上半部。
2. **縮到 96×160**：`LANCZOS`。
3. **白底改黑**：`min(RGB) > 225` 的像素，只要與圖邊相連（`cv2.connectedComponents`，4 連通），就設為黑。
4. **調色盤**（每角色一組，見 `experiments/flux/fc2.py` 的 `SIDE`）：
   - 組 0：`[黑] + SIDE[角色]`（服裝色 3 色）
   - 組 1：`[黑] + SKIN`，`SKIN = [0x17, 0x36, 0x30]`（固定膚色）
5. **每個 8×8 塊選一組**：OKLab 距離，取塊內每像素到組內顏色的最近距離，加總較小者。
6. **Floyd-Steinberg**：逐像素取同組最近色，誤差依 `7/16、3/16、5/16、1/16` 傳給右、左下、下、右下。誤差**只傳給同一組的塊**，跨塊不傳。
7. **驗證**：每個 8×8 塊實際顏色數 ≤ 4。以 8 角色共 240 塊檢查，本次結果為 0 塊超過。

C 法**不使用** `fc2.RIM`（黑髮邊緣光）、`fc3` 的深色提亮、臉部平涂。

## 4. 已驗證的事實

- **頭太小是糊的主因**，不是網點，也不是取樣比例。Lanczos、Box、兩步縮放、Point 四種縮法轉出來差不多。
- 放大頭部（tight 裁切）後五官明顯清楚。代價是兵器末端與部分髮飾會被切掉（凱、林小鈴、雷克斯）。

## 5. 腳本位置

- `experiments/flux/gen.py`：生圖
- `experiments/flux/fsface.py`：C 法轉換（`tight` 模式）；另含 D 法的 `tight_flat`
- `experiments/flux/fsfc.py`：無裁切的分塊 Floyd-Steinberg（A 法基礎）
- `experiments/flux/fc2.py`：調色盤來源 `SIDE`、`SKIN`、`BK`，含 OKLab 最近色轉換
- 相依：`fsface.py` 與 `fsfc.py` 的 `pal_rgb`、`BK` 來自 `fc2.py`；`fc2.py` 依賴 `FCSF001_Claude/tools/neslib.py` 與 `nesimg.py`。

## 6. 尚未做

- 閉眼、張嘴版本。
- 把 C 法整合進 `build.py`。
- 在遊戲內看實際效果。
- 兵器末端被切掉的問題。
- 影丸面罩的配色（下次生圖要避開）。
- 版權：FLUX.2-klein 目錄內沒有授權檔，採用前要確認（已列入 `THIRD_PARTY.md` 的注意事項）。

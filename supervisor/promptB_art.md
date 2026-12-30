你是 nesgalgam001 專案的文案 + 美術合成工程師。工作目錄 /root/nesgalgam001。第一動必須是工具呼叫,全程繁體中文,不要問問題,自己做完。用 `/usr/bin/python3`(有 numpy+PIL 13)。

## 專案
NES(紅白機)gal game:台灣高校、宅男後宮、同級生式(日程/地點/角色/對話選項/好感度/事件/立繪CG)。女性角色色氣但**絕不 18x**(不可裸露性器官、不可性行為;泳裝/內衣/親密氛圍可以)。文字用繁體中文。

## 現有素材(會由 FLUX 產生在 `art/raw/`)
- 女角立繪(384×480,胸像,單色背景):`ch_<name>_<expr>.png`
  - name:yizhen(林宜臻 學生會長 黑長直 冷豔)、yutong(陳語彤 青梅竹馬 棕馬尾 活潑)、xinyan(黃心妍 圖書委員 眼鏡 文靜)、yuqing(張羽晴 籃球社 短髮 開朗)、xiaozhu(吳筱筑 音樂班 長捲髮 氣質)、zhihan(蘇芷涵 園藝社 辮子 溫柔)
  - expr:smile、shy
- 背景(512×480):`bg_<key>.png`。key:class(教室)、hall(走廊)、library(圖書館)、gym(體育館)、roof(屋頂)、yard(中庭)、nurse(保健室)、music(音樂教室)、gate(校門口)、shop(福利社)、sakura(櫻花道)、club(社團教室)
- 事件 CG(512×480):`cg_<key>.png`。key:festival(校慶)、sports(運動會)、sunset(放學夕陽)、rain(雨天)、beach(海邊)、graduation(畢業)
> 若某些檔案還沒生成,先做別的步驟,之後再重跑。可以用 `ls art/raw/` 檢查。

## 任務 1:`tools/script_zh.py`(劇情文案)
寫出完整可玩、**一輪約 30 分鐘**的故事資料。格式(自行照此結構,讓 build 端好讀):
```python
CHARS = {'yizhen': {'name':'林宜臻','title':'學生會長'}, ...}   # 6 女角
LOCATIONS = {'class':'教室','hall':'走廊', ...}                  # 對應 bg key
# 每個 beat 是 dict,依序:
#  {'bg':'class','ch':'yizhen','expr':'smile','pos':'c'|'l'|'r','who':'宜臻','text':'第一行/第二行'}  -> 對話
#  {'choice':[('選項A', {'yizhen':3}), ('選項B', {'yizhen':1})]}   -> 選項(好感度增減)
#  {'cg':'cg_festival'}                                            -> 事件 CG(整張圖)
#  {'end':'yizhen'}                                                -> 該路線結局
ROUTES = {'yizhen':[ ...beats... ], 'yutong':[...], ...}       # 每條路線 至少 60 個 beat(含對話+選項)
ALONE  = [...]   # 開場(主角自我介紹、校園導覽)約 15 beat
ENDING = {'yizhen': [...beats...], ...}  # 各角色結局 約 10 beat
TITLE = {'text':'台灣高校 戀愛物語','sub':'～ 同級生 ～'}
CREDIT = [...]
```
- 每條路線 60+ beat,**總對話行數 ≥ 500 行**;text 用 `/` 分行,每行 ≤ 15 個中文字。
- 角色講話要有個性、色氣擦邊(曖昧、害羞、制服、泳裝、距離感),但零 18x。
- 地點要換(bg 要多元)。expr 只用 smile/shy,pos 用 c/l/r。
- 選項每個路線至少 5 個,好感度會累積。
- 文字用繁體中文,不要用簡體。
- 每條路線最後一個 beat 是 `{'end': key}`。

## 任務 2:`tools/compose.py`
用 PIL 把素材合合成 NES 要用的 256×240 全螢幕圖:
1. 讀 `tools/script_zh.py`,蒐集所有會出現的場景:
   - 每個 `(bg,ch,expr,pos)` 組合 → 一張 `art/scenes/<bg>__<ch>_<expr>__<pos>.png`
   - 每個 `cg` key → 直接由 `art/raw/cg_<key>.png` 縮成 256×240 → `art/scenes/cg__<key>.png`
   - 另外做 `art/scenes/title.png`(用 bg_sakura 或 bg_yard + 標題字當底;標題文字可先留空,引擎會畫)
2. 合成方式:
   - 背景 LANCZOS 縮到 256×240(直接縮,不要先放大)。
   - 立繪:先用 flood-fill 從四邊把「接近邊框底色」的區域設為透明(用 numpy 自己刻;**不要**用 rembg)。取 alpha 的 bounding box,縮到高約 **190px**(等比),依 pos 貼在 x: l→左(約 x=20)、c→中、r→右(約 x=256-w-20),底部對齊 y=190。
   - **最底部 48px(y=192..239)一律覆蓋成對話框**:填深藍 `(16,16,48)`,並在 y=191 與左右各 2px 畫淺色邊框 `(200,200,220)`。這是給文字用的。
   - 事件 CG 不畫對話框?→ 也要畫(引擎一樣會用)。
3. 輸出所有 `art/scenes/*.png`(256×240,RGB)。並把每個場景 id 列表寫到 `art/scenes/index.txt`(一行一個 id)。
4. 另外輸出 `art/gallery/`,內含所有場景圖的複本(檔名同 id),供「圖片回顧模式」用(若 gallery 直接共用 scenes 即可,則在 index.txt 說明)。

## 驗收
- `ls art/scenes/ | wc -l` 數量合理(每路線至少 60 個 beat,但同一 (bg,ch,expr,pos) 會去重 → 可能 30~80 張)。
- 抽 4 張 `art/scenes/*.png` 用 `/usr/bin/python3` 讀進 PIL 印 size 與平均色,確認 256×240。
- 把實測寫進 `art/compose_report.md`(張數、清單、每張大小、合成方法)。末行寫 `STATUS: DONE`。
- 畫面上立繪要「大」:高約 190px、佔畫面大半。

紅線:只改 `/root/nesgalgam001/**`;不要動 `FCSF001_Claude`;不要把它的資產放進來。不要 18x。

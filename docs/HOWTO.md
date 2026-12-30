# 常見修改怎麼做

改完一律：建置 → 四個測試（見文末）→ 看截圖 → `build_web.py` → 提交。

## 改招式與傷害

招式表在 `tools/gamedata.py`。**`H(x, y, w, h, …)` 的座標大多會被忽略**，判定框由角色圖與骨架量出（`hit_box()`）；只有 `x < -20 且 w > 60` 用來標記雙向旋轉招。

| 要改的東西 | 位置 | 注意 |
|---|---|---|
| 一般招、必殺的傷害與屬性 | `gamedata.py` 的 `normals()`、`specials()` | `H_()`/`H()` 的傷害值與 `LOW/HIGH/KD/THROW/HEAVY/BLADE/GB` |
| 出招速度、硬直 | 同上的 `S(姿勢, dur, …)` | `dur` 以 60Hz 填，輸出折半成 30Hz 刻 |
| 飛行道具速度、高度、傷害、段數 | `gamedata.py` 的 `PROJS` | 不在招式表裡 |
| 走速、跳躍、AI 個性 | `gamedata.py` 的 `TUNE` | |
| 防禦削減量、削血比例 | `src/fight.c` 的 `damage()`（`gd = …`、`dmg >>= 3`） | 寫死在程式 |
| 反擊與連段修正 | `src/fight.c` 的 `damage()` | |
| 徒手（兵器脫手）減半 | `src/fight.c` 的 `attack_box()` | |
| 炸彈傷害 | `src/fight.c` 的 `explode()` | |
| 招架窗、防禦值上限、怒氣時間 | `src/fight.h`（`PARRY_TICKS`、`PARRY_LOCK`、`GUARD_MAX`、`RAGE_TICKS`） | |
| 攻擊距離 | 改角色圖或 `sprites.POSES` | 踢擊距離取自骨架關節 `ff` 與受擊框前緣，改 `POSES` 會一起變 |

`PARRY_TICKS` 等改完，`tools/test_combat.py` 的期望值可能要跟著檢查。

## 程式空間（2026-12-24 的餘量）

| 區域 | 剩餘 | 說明 |
|---|---|---|
| FIGHT bank `$8000–$BFFF` | **約 430 bytes** | 戰鬥引擎幾乎滿了 |
| 固定區 `$E000` 之前（`LOWCODE`、`RODATA`） | **約 190 bytes** | 超過時 ld65 報 `STARTUP start address is too low` |
| 固定區 `CODE`（`$E000` 之後） | 約 1KB | 函式不加 pragma 放預設 `CODE` 即進這裡 |
| MENU bank | 約 3.6KB | AI 與 HUD 已住這裡；可仿 `ai_far()` 用 trampoline 搬函式 |
| PRG 資料 bank | 22 個中用了 15 | |
| CHR 1MB | 約 150KB | 每名角色戰鬥圖約 50KB |

查法：`build/map.txt`；或 `od65 --dump-segsize build/*.o`。

## 加或改中文字串

1. 改 `tools/strings_zh.py`（`/` 換行）。
2. 有新字就重做字型子集：下載完整 `zh_hant` BDF 後 `python3 tools/subset_font.py 完整字型.bdf`。也可用環境變數 `BDF_FONT` 暫時指向完整字型。
3. 限制：同一群組（同一畫面）最多 48 個不同中文字（招式表群組已用 44）；對話框寬 28 格（一個中文字佔 2 格），具名對話 2 行、旁白 3 行。
4. 標題畫面的大字寫在 `tools/build.py`（`outline_text`），不在 `strings_zh.py`。
5. 戰鬥中的 sprite 文字（`sprite_text`）**沒有 J、Q、X、Z，會默默顯示成 A**。

## 重做立繪

1. 提示詞在 `tools/art_jobs.py`。注意角色動作另有一份提示詞在 `tools/sprite_gen.py`，兩邊描述目前不完全一致（例如雷克斯的三角帽只出現在立繪）。
2. 生圖與放入素材見 [ART_PIPELINE](ART_PIPELINE.md)。
3. 在 `tools/art_config.py` 更新：`PORTRAIT_SEED`、`FACE`（head / eyes / mouth 框）、`CARD_CROP`。

陷阱：
- `art_variants.py` 遇到已存在的閉眼 / 張嘴圖會**跳過**，換了立繪要先刪舊的，否則沿用舊臉。
- `FACE` 框太大會超過卡片動畫資料 104 bytes（建置時斷言失敗）。
- HUD 小頭像**不是**取自立繪，是 `tools/sprites.py` 的 `HEADS` 手繪像素。

## 重做角色動作圖

陷阱（都不會報錯）：
- `fighter_art.STAND_IN` 讓鐵山的 `charge`、`upr`、`hkick`、`walk2` 使用別張圖，重生的新圖會被忽略。
- 玄冥在入庫前做過手動複製，下列各組檔案內容相同，重生時要分別產生：
  `air=spina`、`block=walk2`、`cblock=crouch`、`ckick=cpunch`、`dizzy=idle0=walk0`、`hkick=kick`。
- 提示詞超過 77 token 會被靜靜截掉（現有 192 條中有 24 條）。

## 加一個角色（牽動很多，請先估工）

資料：`sprites.CHARS`（角色清單與順序的來源）、`sprites.HEADS`、`sprite_gen.CHARS`、`art_jobs.CHARS` 與 `ENDINGS`、`art_config`（`PORTRAIT_SEED`、`FACE`、`CARD_CROP`、`ENDING_FILE`）、`fighter_art.LOOK` 與 `draw_weapon()`（沒寫會拿到大太刀）、`gamedata.TUNE` 與 `specials()`、`strings_zh`（`CHAR_ORDER` 順序須與 `sprites.CHARS` 一致，以及名字、稱號、台詞、結局、招式名）。

寫死 8 人的程式：
- `tools/build.py`：`char_pal[8][4]`、以主色為鍵的 `alt` 對照表
- `src/menu.c`：選角 2×4 格子、多處 `& 7`、`side*8+ch`
- `src/core.c`：`arcade_order[8]`、`shuffle_order()`、`rnd() % 7`

## 語音與鼓聲

取樣快取在 `art/voice/dpcm.json`。改了 `music.py` 的取樣內容要**刪掉這個檔**才會重做（需要 espeakng-loader）。

## 測試能保證什麼

| 指令（先建置，需要 `build/labels.txt`） | 通過條件 | 仍要人工看 |
|---|---|---|
| `test_controls.py` | 17 種指令都觸發對應招式 | |
| `test_combat.py` | 13 項規則斷言 | |
| `test_flows.py` | 能進標題、各流程不當掉、CPU 對打畫面沒凍結 | **不檢查流程是否真的走到結局**，要看輸出的 `*.png` |
| `test_sprites.py` | **沒有通過條件**，只報數字 | 目前基準：約九成影格某線超過 8 個、超過 16 個約 2–4% |

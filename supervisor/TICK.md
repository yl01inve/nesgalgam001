回合指令(每 10 分鐘一次,持續到 STATUS.md 第一行變成 DONE 或 STOPPED):

1. 讀 `supervisor/SUPERVISOR.md`(你的合約)、**`supervisor/USER_UPDATE.md`(使用者最新指令,優先於合約舊文)**、`supervisor/state.md`、`supervisor/STATUS.md`。
2. 用 `date -Is`、`pgrep -af "model deepseek|model muse"`、`tail -c 800 worker*.log`、`ls -lt` 判斷:
   - worker 還活著嗎?有沒有實際產出(新檔案/新 log 行)?
   - 距離上次推進幾分鐘?
3. 依合約處置:
   - worker 死了或沒進展 → 換方法或**換模型**重起(背景 + log),不要只叫它「再試一次」。
   - 同一障礙同方法 >5 分鐘 → 強制換路線。
   - 進度項目完成 → 立刻推進下一項(生圖 → 轉圖 → 進 ROM → 測 → 再下一批)。
4. 每回合至少完成一件**具體產出**(一個可執行的檔案、一張轉好的圖、一次實測結果)。
5. 更新 `supervisor/STATUS.md`(第一行 RUNNING/DONE/STOPPED)與 `supervisor/state.md`。
6. 結束回合。第一動必須是工具呼叫;不要前景 sleep 等 worker;不要問問題。

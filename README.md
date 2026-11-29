# E3 小幫手

在 Mac 上每 30 分鐘檢查一次 NYCU E3（Moodle），有以下更新時推送到 Discord：

| 類型 | 觸發時機 |
|---|---|
| 新作業 | 行事曆出現新的待辦作業或活動 |
| 截止提醒 | 截止前 24 小時、3 小時各提醒一次（繳交後不再提醒） |
| 新公告 | 各課程「公告」討論區有新貼文；內文太長時用 `agy`（`gemini-4-hydrogen-medium`）摘要 |
| 教材 | 課程頁面新增或更新檔案、資料夾、連結、頁面 |
| 成績 | 有新成績，或成績有變動 |

資料都來自 Moodle 官方 Web Service API（跟 Moodle App 用的一樣），不解析網頁 HTML。

> 注意：這個工具用你自己的 E3 帳密登入，只讀取你自己帳號看得到的資料，不會存取其他人的資料。使用前請自行確認學校對 E3 與帳號使用的相關規範；因使用本工具產生的任何後果，由使用者自行負責。本專案與國立陽明交通大學無關，也不是官方工具。

> 為什麼不用 GitHub Actions：E3 從 2026/11/27 起會擋 GitHub 雲端主機的連線（連線逾時），所以改成從台灣的網路，也就是這台 Mac 上執行。

## 安裝

1. 把密碼存進 macOS Keychain。每個指令都會提示你輸入值，輸入的內容不會留在 shell history：

   ```bash
   security add-generic-password -U -s e3notify -a E3_USERNAME -w
   security add-generic-password -U -s e3notify -a E3_PASSWORD -w
   security add-generic-password -U -s e3notify -a DISCORD_WEBHOOK_URL -w
   ```

2. 安裝並啟動 launchd agent：

   ```bash
   scripts/install.sh
   ```

   這個指令會建立 `.venv`、把 `state/state.json` 搬到 `~/Library/Application Support/e3notify/`（目標已經存在就不搬），然後註冊 `com.e3notify`。註冊後會立刻執行一次，之後每 30 分鐘執行一次。

改了程式碼或 `requirements.txt` 之後，再跑一次 `scripts/install.sh` 就會更新。要移除的話執行 `scripts/uninstall.sh`。

## 日常使用

- 記錄檔：`~/Library/Logs/e3notify.log`（超過 5 MB 會自動輪替成 `.old`）
- 手動執行一次：`launchctl kickstart gui/$UID/com.e3notify`
- 預覽會推送哪些項目，不寫入 state：`scripts/run.sh --dry-run`
- 強制重建 baseline：`scripts/run.sh --init`
- 換了 E3 密碼：用上面同一個 `security add-generic-password -U ...` 指令更新即可

Mac 睡眠時不會執行，醒來後會補跑一次。睡眠期間到期的「24 小時」或「3 小時」提醒，醒來時才會送出。

## 運作方式

- state 存在 `~/Library/Application Support/e3notify/state.json`，記錄已經通知過的項目 key，以及最後一次看到它的日期。超過 60 天沒再出現的 key 會自動清掉。第一次執行時只建立 baseline，不推送。
- 每批訊息要等 Discord 回應成功後才寫入 state，所以中途失敗的話，下次會補發。
- 某個 checker 失敗時，其他 checker 照常執行。只要連續 3 次執行失敗（例如密碼錯誤、E3 停機），Discord 就會收到一則警告，恢復時再收到一則「已恢復正常」。
- 長公告的摘要是在空的暫存資料夾裡以 `agy --sandbox` 執行的，大約要 5 到 10 秒。`agy` 找不到、或執行失敗時，就改成送出截斷的原文。可以用 `E3_SUMMARY_MODEL` 換 model，用 `AGY_BIN` 指定 agy 的路徑。
- 剛從睡眠醒來、網路還沒連上時，登入會重試 3 次，每次間隔 20 秒。

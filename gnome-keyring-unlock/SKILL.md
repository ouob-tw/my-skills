---
name: gnome-keyring-unlock
description: 'Use when `gh` or `git push` over https fails on a Linux host after a reboot (`HTTP 401: Requires authentication`, `could not read Username`) because the GNOME keyring login collection is locked, or when the secret service reports a locked collection. Unlocks it with a password injected through `pd run`.'
compatibility: Linux desktop session running gnome-keyring-daemon, with uv and pd available.
---

# 解鎖 GNOME 鑰匙圈

主機重開後，GNOME 鑰匙圈的 login collection 是鎖住的。`gh` 和 git 的 https 憑證存在裡面，所以會出現 `HTTP 401: Requires authentication` 或 `could not read Username`。沒有人從桌面登入時不會自動解鎖，要用本技能的程式解開。

## 流程
1. **先看是否鎖住**（不需要密碼）：
   ```bash
   uv run -q --no-project --with jeepney python -I <本技能目錄>/scripts/unlock_keyring.py
   ```
   印出 `already unlocked` 就是已解開，問題在別處，不用往下做。結束碼 4（變數沒設）表示鎖住，繼續第 2 步。
2. **找密碼項目**：login 鑰匙圈的密碼通常是這台主機登入帳號的密碼。先 `pd items` 用主機名或帳號篩選項目（例如 `pd items | grep -i -A2 <主機名>`），找這台主機的帳號項目；不要猜名稱，找不到或有多個可能時問使用者。
3. **解鎖**：
   ```bash
   pd run --item '<pd 項目>' --field password=KEYRING_PASSWORD -- uv run -q --no-project --with jeepney python -I <本技能目錄>/scripts/unlock_keyring.py  # betterleaks:allow（KEYRING_PASSWORD 是變數名，不是密碼）
   ```
   `pd run` 需要使用者核准讀密碼，等待核准的做法照 pd 技能。印出 `Locked is now false` 就成功了。
4. **確認**：`gh auth status` 正常，或重跑原本失敗的 `git push`。

變數名可以換：`--field password=MY_PW` 搭配程式的 `--env-var MY_PW`。

## 密碼處理
- 程式只從環境變數讀密碼，不收命令列參數，不印出、不寫檔。變數只存在 `pd run` 啟動的這一個指令裡，指令結束就沒了。
- 不要自己 `echo` 密碼、把它放進命令列或寫進檔案。密碼只經過 `pd run` 注入。

## 結束碼與處理

| 結束碼 | 意思 | 怎麼做 |
|---|---|---|
| 0 | 已解鎖，或本來就沒鎖 | 繼續原本的工作 |
| 1 | 密碼錯，仍鎖住 | 確認選對 pd 項目；**不要重複嘗試**，問使用者 |
| 2 | 連不到 session D-Bus 或沒有 secret service | 在桌面登入的 session 裡執行，或設 `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus`；確認 `gnome-keyring-daemon` 有在跑 |
| 3 | 不是 GNOME keyring，或沒有 login collection | 本技能不適用（例如 KWallet、KeePassXC），告訴使用者 |
| 4 | 鎖住但密碼變數沒設或是空的 | 用第 3 步的 `pd run` 執行 |

## 要知道的行為
- 用的是 gnome-keyring 的內部介面 `UnlockWithMasterPassword`，不跳出圖形密碼視窗，所以沒有螢幕也能用；其他 secret service 實作沒有這個介面。
- 只解開 login collection，其他鑰匙圈不動。
- 不會開機自動解鎖：每次都要使用者在 pd 核准讀密碼。

## 測試
```bash
cd <本技能目錄> && uv run -q --no-project --with jeepney --with pyyaml python -m unittest discover -s tests
```
其中一組測試會開私有 D-Bus 和暫存 HOME，建立拋棄式 login 鑰匙圈再鎖住、解鎖，不碰真實鑰匙圈。

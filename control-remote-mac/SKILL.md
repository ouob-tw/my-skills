---
name: control-remote-mac
description: Use when an agent on another machine must operate a physical Mac's desktop over the network, including when the Mac is locked and needs unlocking first, or when agent-desktop over SSH times out or cannot find node.
compatibility: Needs SSH key login to the Mac, Screen Sharing (VNC) enabled on the Mac, agent-desktop installed on the Mac, and uv plus pd on the controlling machine.
---

# 遠端操作實體 Mac

分工：**VNC 只負責解鎖，解鎖後用 SSH 在 Mac 上執行 `agent-desktop` 操作。**
Mac 鎖住時 `agent-desktop` 只會逾時失敗，SSH 下用 `osascript` 打密碼也會被系統擋掉，只有螢幕共享（VNC）能在鎖定畫面輸入。

## 前置條件（第一次用某台 Mac 時確認）
- SSH 能用金鑰登入。若還允許密碼登入，建議使用者改成只收金鑰。
- 系統設定 → 一般 → 共享 → 打開「螢幕共享」。登入用 Mac 帳號加密碼即可，不必另設 VNC 密碼。「任何人可以要求取得控制螢幕的權限」建議關掉。
- Mac 上的 `agent-desktop` 已有輔助使用、自動化、螢幕錄製三項權限：
  `ssh <mac> 'zsh -lic "agent-desktop permissions"'`，三項都要是 `granted`。
- 帳密在 pd：先 `pd items` 找那台 Mac 的項目，不要猜名稱。

## 流程
1. **看有沒有鎖住**
   ```bash
   ssh <mac> 'ioreg -n Root -d1 | grep -o "CGSSessionScreenIsLocked\"=Yes"'
   ```
   有輸出就是鎖住；沒有輸出就是已解開，直接跳到第 3 步。
2. **解鎖並保持 VNC 連線**（背景執行，記下 PID）
   ```bash
   ssh -fN -o ExitOnForwardFailure=yes -L 5901:localhost:5900 <mac>   # VNC 本身沒加密，走 SSH
   export VNC_SERVER=localhost::5901
   pd run --item '<pd 項目>' --field username=MAC_USER --field password=MAC_PW -- uv run -q --no-project --with vncdotool python -I <本技能目錄>/scripts/unlock_hold.py &  # betterleaks:allow（MAC_PW 是變數名，不是密碼）
   ```
   等約 5 秒後重跑第 1 步確認已解開。仍鎖住時，用 `vncdotool capture` 截圖看畫面，不要一直重試密碼。
3. **操作**：一律用登入 shell 包起來，否則找不到 node：
   ```bash
   ssh <mac> 'zsh -lic "agent-desktop snapshot"'
   ```
   指令細節看 agent-desktop 技能。讀不到內容的畫面（遊戲、自繪介面）才退回 VNC 截圖點座標。
4. **收尾**：kill 第 2 步的 PID 結束 VNC 連線（Mac 會自動鎖回去），再依 PID 關掉 SSH 轉接。

## 要知道的行為
- **VNC 連線一斷，Mac 就自動鎖回去。** 所以 `unlock_hold.py` 會一直連著，直到被停止或超過 `HOLD` 秒（預設 1800）。工作比較久就調大 `HOLD`。
- 密碼要逐字慢慢打，送出要用 `return`，`enter` 沒反應；腳本已處理。
- 鎖定畫面不用先點頭像，直接打字密碼框就會出現。
- 開了 FileVault 的 Mac 重開機後，第一個密碼畫面 VNC 和 SSH 都還不能用；需要遠端重開機時改用 `sudo fdesetup authrestart`。
- 測試時要從 SSH 鎖螢幕：`osascript -e 'tell application "System Events" to keystroke "q" using {control down, command down}'`。這是使用者正在用的電腦時，先問過再鎖。

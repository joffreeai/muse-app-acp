# muse-subagent

[English](README.md) · **繁體中文**

讓你的 coding agent 把任務交給 [Muse](https://muse.ai)（Meta 的 AI agent App），再把做好的檔案拿回來。支援 Mac、Windows 和 Linux 上的 Claude Code、Codex 和 T3 Code，但目前只在 Mac 上用 Muse 實測過，詳見[測試狀況](#測試狀況)。

[![Tests](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml/badge.svg)](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

![在你的電腦上，Claude Code、Codex 或 T3 Code 把需求交給 muse-subagent，它會在資料夾裡放進一個任務。Muse 的電腦上有一支小腳本，每分鐘來問一次有沒有任務，有的話就叫醒 Muse。Muse 拿走任務，再把成果送回來。](docs/images/architecture.zh-TW.png)

你對 agent 說：

> 請 Muse 用平穩的語氣朗讀 script.txt，存成 MP3。

幾分鐘後，MP3 就在你的電腦裡，agent 接著往下做。

**運作方式：** Muse 的電腦每分鐘會透過你的 Tailscale 網路，用 SSH 連到你的電腦，問有沒有任務。它在你的電腦上只能啟動一支程式，就是 `muse-gate`（詳見[安全](#安全)）。

**為什麼用 Muse？** 它用 Meta 自家的模型製作語音和圖片，也能把它們做成短片。每個 Muse 帳號都有一台雲端電腦，Muse 就在上面工作，用的是 Muse 的每週額度，不是你 coding agent 的額度。

這裡說的是 Muse App（muse.ai）。Meta 另外有一個在終端機裡用的 coding agent，叫做 Muse Code，是不同的產品。

## 安裝與設定

你需要：

- 一個 Muse 帳號，免費方案就夠用，只有 [Meta 的影片模型](#使用前要知道的事)例外；
- 一台 macOS、Windows 11 或 Linux 電腦（不支援 WSL），以及這台電腦的系統管理員權限；
- 這台電腦上要有一個 coding agent。如果還沒有，可以安裝 [Claude 桌面版 App](https://claude.com/download)，打開裡面的 **Code** 分頁，需要 Claude 付費方案；
- [Tailscale](https://tailscale.com)，一種 VPN，能把你的裝置連成一個私人網路，免費帳號就夠用；
- Git，以及 Python 3.9 以上版本。缺少的話，agent 會帶你安裝。

對你的 coding agent 說：

> 幫我安裝 https://github.com/joffreeai/muse-subagent ，並帶我一步一步設定好。

它會照著[設定步驟](docs/setup.md)（英文）帶你做，並請你處理只有你能做的事：

1. 開啟這台電腦的 SSH 伺服器，讓 Muse 連得進來。
2. 讓 Muse 的電腦加入你的 Tailscale 網路。
3. 把 Muse 的 SSH 公鑰加到這台電腦。
4. 把三則訊息貼到你和 Muse 的對話裡。這些訊息告訴 Muse 怎麼連線、連到哪台電腦、怎麼查看有沒有任務，以及要遵守哪些規定。

你也可以全部自己動手做，每個步驟都寫在那一頁。

**設定完成後，你的電腦會有這些改變：** 多了這個程式和一個放任務的資料夾，SSH 伺服器會開著，SSH 金鑰清單多一行，agent 的設定檔多一筆，而且接上電源時不再自動睡眠。[如何全部移除](docs/setup.md#later)（英文）。

## 使用方式

用平常說話的方式交代就好。你的 agent 會寫好任務、送出 Muse 需要的檔案，再把成果拿回來。

| 在哪裡用 | 會怎麼進行 |
|---|---|
| **Claude Code** | Claude 通常會繼續做別的事，成果好了會自動送到 |
| **Codex** | Codex 會等成果回來，或先做別的事，晚點再去拿 |
| **T3 Code** | Muse 是一個 provider，和 Claude、Codex 並列。你可以直接和 Muse 開一個 thread，也可以讓其他 agent 把任務交給它 |

- **接著修改。** 說「一樣的內容，語氣再溫暖一點」，Muse 就會拿到上一個任務和它的檔案。
- **可以隨時關掉 agent。** Muse 會繼續做，之後在新的對話裡，你的 agent 還是拿得到成果。
- **所有檔案**都在 `~/muse-tasks/` 裡。

其他支援 MCP（Model Context Protocol）或 ACP（Agent Client Protocol）的工具應該也能用，但都還沒測試過。

## 使用前要知道的事

- 適合幾分鐘到一小時的工作，不適合即時聊天。Muse 每分鐘查看一次有沒有任務，一次做一個。
- Muse 每次最多做 10 分鐘。做不完的任務會自動分次接著做，總共最多六次。
- 任務失敗時，已經做好的檔案還是會送回來。
- 使用免費方案時，任務不能用 Meta 的影片模型，要訂閱 Muse 才行（2026 年底實測）。不過 Muse 還是能用圖片加上緩慢的運鏡、配音和字幕，做成短片。
- 一個任務最多可以送 1 GB 的檔案給 Muse，Muse 最多傳回 2 GB。
- Muse 的每週額度用到 95%，就不再接新任務。這時候，或是連不到 Muse 的時候，你的 agent 會收到說明，可以改用別的方法完成。
- 電腦睡眠時，例如闔上筆電，任務會等到電腦醒來再繼續。交出去一天後還沒做完的任務，就算失敗。

## 安全

- **交給 Muse 的東西，都會送到 Meta 的伺服器：** 任務內容和附上的檔案都是。程式只送專案資料夾或暫存資料夾裡的檔案，隱藏檔一律不送，例如 `.env`。
- **Muse 的金鑰在你的電腦上只能啟動一支程式。** 這支程式是 `muse-gate`，它在一個資料夾裡發任務、收成果。它不提供 shell，所以 Muse 看不到你電腦上的其他東西。Muse 每次連進來，你的電腦都會記錄下來。
- **按照規定，agent 交出去的任務不能動用你連接到 Muse 的其他服務，** 例如你的信箱。只有你自己在 T3 Code 裡傳給 Muse 的訊息才可以。這條規定寫在[守則](muse-side/charter.md)（英文）裡，設定時會交給 Muse。守則要靠 Muse 自己遵守，技術上並沒有強制。
- **設定完成後，還有兩個入口開著，建議你關上。** Tailscale 預設讓所有裝置互相連線，所以 Muse 的電腦也連得到你的其他裝置。另外，任何連得到這台電腦的裝置，都能嘗試用密碼登入 SSH 伺服器。你的 agent 可以[帶你處理](docs/security.md#close-two-more-doors)（英文）。
- **這個程式只用 Muse 本來就有的功能：** 排程腳本、Tailscale 連接器和 SSH。它不用瀏覽器 cookie，也不用 Muse 的非公開 API，因為 Muse 的條款禁止這麼做。

詳見[安全說明](docs/security.md)（英文）。

## 測試狀況

| | Mac | Windows | Linux |
|---|---|---|---|
| **用 Muse 實測** | Claude Code 2.1.341 和 2.1.358、T3 Code 0.1.17 | 尚未實測 | 尚未實測 |
| **用模擬程式代替 Muse** | 每次修改程式，都會測試設定流程和完整的任務 | 同左，另外測過 Codex 0.180.0 | 同左，另外測過 Codex 0.180.0 |

實測是在 2026 年底用一個免費方案的帳號做的。Mac 上的 Codex 只測試過連線。完全沒測試過的有：Windows 和 Linux 上的 T3 Code、同時使用多個帳號，以及其他工具。它們也許可以用，歡迎[回報你的結果](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md)。[完整的測試內容](CONTRIBUTING.md#what-is-tested)（英文）。

## 給 coding agent

- **安裝：** 從頭照著 [docs/setup.md](docs/setup.md) 做。裡面寫明哪些步驟由 agent 做，哪些只有使用者能做。
- **使用：** 讀 [SKILL.md](SKILL.md)，了解什麼時候該把任務交給 Muse、怎麼寫出 Muse 做得完的任務，以及怎麼拿到成果。
- **修改這個 repo：** 讀 [AGENTS.md](AGENTS.md)。

## 更多說明（英文）

- [疑難排解](docs/troubleshooting.md)：每個錯誤訊息的意思和處理方法
- [運作方式](docs/how-it-works.md)：從提出需求到拿到成果
- [muse-gate](docs/gate.md)：Muse 在你的電腦上能做什麼，以及所有的限制
- [參與開發](CONTRIBUTING.md)

## 授權

[MIT](LICENSE)。本專案與 Meta、Anthropic、OpenAI 和 T3 Code 無關，也未獲得它們的認可。

由 [Joffree AI](https://joffree.ai) 製作。

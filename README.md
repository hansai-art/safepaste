# 安心貼 safepaste

**機密文件也能安心貼給 AI。**

把客戶名、統編、身分證這些敏感資料留在自己電腦裡，只把「代號版」貼給雲端 AI 分析，拿回結果再自動換回真名。

<p align="center">
  <a href="https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe"><img alt="下載 Windows 安裝檔" src="https://img.shields.io/badge/Windows-%E4%B8%8B%E8%BC%89%E5%AE%89%E8%A3%9D%E6%AA%94-0078D4?style=for-the-badge&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik0zIDNoOHY4SDN6TTEzIDNoOHY4aC04ek0zIDEzaDh2OEgzek0xMyAxM2g4djhoLTh6Ii8%2BPC9zdmc%2B"></a>
  <a href="#macos"><img alt="macOS 安裝" src="https://img.shields.io/badge/macOS-%E5%AE%89%E8%A3%9D%E6%8C%87%E4%BB%A4-000000?style=for-the-badge&logo=apple&logoColor=white"></a>
  <a href="#方法一請-ai-幫你裝"><img alt="請 AI 幫你裝" src="https://img.shields.io/badge/%E8%AB%8B%20AI-%E5%B9%AB%E4%BD%A0%E8%A3%9D-D97757?style=for-the-badge&logo=anthropic&logoColor=white"></a>
</p>

[English](README.en.md) ・ [使用手冊](docs/tutorial.zh-TW.md) ・ [產品規格](docs/PRD.md) ・ [威脅模型](docs/threat-model.md)

![複核頁面](docs/images/03-review.png)

---

## 這是什麼

你想用 AI 分析一份客戶合約，但把原文貼上去，資料就等於離開公司了。

安心貼在你的電腦上先把敏感資訊換成代號：

```
原文    宏發精密工業股份有限公司的王測明經理表示，本季營收成長 12%
     ↓  本機處理（不連網）
代號版  公司A 的 客戶A 經理表示，本季營收成長 12%
     ↓  你自己貼給 ChatGPT / Claude / Gemini，AI 只看得到代號
AI 回覆 建議與 公司A 重新議約，並確認 客戶A 的授權範圍
     ↓  貼回工具，本機還原
結果    建議與宏發精密工業股份有限公司重新議約，並確認王測明經理的授權範圍
```

對照表只存在你的電腦，永遠不會上傳。

## 四道防線

單靠 AI 模型抓敏感資料一定會有漏網，所以我們疊了四層：

| 防線 | 做什麼 | 性質 |
|---|---|---|
| 1. 規則 + 模型偵測 | 台灣身分證、統編（含法定檢核碼驗證）、手機、市話、email、信用卡、銀行帳號，加上 AI 模型辨識人名 / 公司名 / 地名 | 會漏，但涵蓋面廣 |
| 2. 對照表回掃 | 拿對照表裡每個真名與別名回頭掃一次替換後全文，發現殘留就地補上並警示 | 純程式碼，確定性 |
| 3. 本地 AI 複核 | 本機小模型讀「替換後」的文件，找漏網的敏感字串，並模擬攻擊者列出「就算換了名字仍可能被推出身分」的線索 | 只加警示，不當閘門 |
| 4. 人工確認 | 畫面標紅逐項核可，還有未確認項目就不准匯出 | 最終安全閥 |

**還原是 100% 可靠的**：替換與還原全由程式碼負責，本地 AI 只負責提醒，不碰替換與還原。

**偵測不宣稱 100%**：任何自動偵測都有漏網。學術研究（[PAPILLON](https://arxiv.org/abs/2410.17127)）顯示同類架構最佳情況仍有約 7.5% 殘餘洩漏。所以第四道防線是人，這是設計，不是偷懶。

### 實測數字

我們用 120 句虛構的繁中商業文句（[golden set](benchmarks/golden_set/zh_tw_golden.jsonl)）實測第一道防線的 AI 模型部分：

| 類型 | Precision | Recall | F1 |
|---|---|---|---|
| 人名 | 0.820 | 0.962 | 0.885 |
| 公司 / 組織 | 0.778 | 0.757 | 0.767 |
| 地點 | 0.810 | 1.000 | 0.895 |
| **整體** | 0.799 | 0.860 | **0.828** |

（預設引擎 GLiNER，重疊即算命中；完整數字含嚴格評分見 [benchmarks/results.md](benchmarks/results.md)）

**這張表要這樣讀**：公司名的 recall 是 0.757，代表大約每四個公司名就有一個模型沒抓到。這不是缺陷報告，這是為什麼要有另外三道防線。台灣格式的證號、電話、email 走的是規則加檢核碼，那部分是確定性的，不在這張表裡。

CPU 上平均每句約 320 毫秒。

### 想要更高的覆蓋率：加開 CKIP

設定裡可以加開中研院的 CKIP 中文模型，與預設模型**一起跑並取聯集**（不是二選一）。兩個模型的弱點落在不同類別，所以合起來每一類都不會比單跑差：

| 類型（Recall） | 預設 GLiNER | 只用 CKIP | 兩者聯集 |
|---|---|---|---|
| 人名 | 0.962 | 0.923 | **1.000** |
| 公司 / 組織 | 0.757 | 0.811 | **0.824** |
| 地點 | **1.000** | 0.824 | **1.000** |
| 漏抓總數 | 20 | 21 | **13** |

代價一併列出：誤報從 31 增為 38（120 句多 7 個），每句從 320 毫秒增為 450 毫秒。這個交換對遮蔽工具是划算的，因為漏抓會外洩真實資料，多抓只是多蓋幾個字，而且第四道防線的人工複核可以把多抓的取消掉。

CKIP 授權是 GPL-3.0，與本工具的 MIT 不同，所以是選配、預設不裝，啟用前介面會另外說明並請你確認。

### 更難的一關：完整文件與「同一個人的所有寫法」

上面兩張表都是逐句計分，這對工具太寬容了。真實文件裡同一個人會先出現全名、後面變成「林經理」、再變成「佳穎」，而**只要有一種寫法沒被蓋住，這個人就等於沒被保護**。

所以我們另外做了 7 份完整的虛構商業文件（[hard set](benchmarks/hard_set/hard_documents.jsonl)，會議紀錄、合約摘要、報價單、email 往來、內部備忘錄、財報摘要、客訴紀錄，共 118 個實體、45 個人與公司），改用「一個人的所有指稱都被蓋住才算過」來計分：

而且計分方式也換了。前面兩張表問的是「偵測層框對了沒」，這裡問的是**真正該問的問題：這份文件處理完之後，敏感字串還在不在**。做法是跑完整管線拿到替換後的文字，再逐一檢查每個敏感字串有沒有殘留（[run_leak_benchmark.py](benchmarks/run_leak_benchmark.py)）。

| 設定 | 敏感字串未外洩 | 每個人 / 公司完全未外洩 |
|---|---|---|
| 預設（GLiNER） | 95.8%（113/118） | 91.1%（41/45） |
| 加開 CKIP 聯集 | **99.2%（117/118）** | **97.8%（44/45）** |

漏的幾乎都是同一類：職稱簡稱（林經理）、暱稱（佳穎）、英文名（Amy）、公司簡稱（昌隆）。全名幾乎都抓得到。所以第二道防線會從抓到的全名自動推導出這些寫法，只採用**確實出現在這份文件裡**的候選，再由對照表回掃蓋掉。這一步不增加誤報。

用預設引擎跑完，全部 7 份文件裡只剩 5 個字串外洩；加開 CKIP 後只剩 1 個，是一個從頭到尾只出現過一次、而且全文沒有出現對應全名的暱稱。那種情況沒有東西可以推導，只能靠第三、四道防線。

第三道防線接手的就是剩下那 5 個。它不替換，只把可疑字串指出來讓人看，所以它的成績是「指認率」：在低配電腦才會用到的最小模型（phi4-mini，2.5 GB）上，**5 個殘留指得出 3 個**，同時多回報 5 筆不是殘留的東西。指不出來的兩個是一個完全沒被偵測到的公司全名和一個地名。也就是說，它補得到最難自動推導的那一類（只有名沒有姓、暱稱），但補不完，這正是為什麼第四道防線是人。更大的複核模型應該會更好，不過這台開發機只有 8 GB 記憶體，沒有實測過的數字就不寫。（這段數字要自己重跑的話：`python benchmarks/run_leak_benchmark.py --engines gliner --llm`，需要 Ollama。上表的兩個設定則不需要。）

**所以如果你處理的是真實的中文商業文件，建議把 CKIP 打開**，它把外洩率從 4.2% 降到 0.8%。授權是 GPL-3.0（與本工具的 MIT 不同）所以預設不裝，但這個差距值得你花那一次同意的時間。

台灣格式的統一編號、身分證字號、手機、市話、email 走的是規則加法定檢核碼，在這份測試集上零外洩。**殘餘風險全部集中在人名與公司名。**

（偵測層本身的 span 準確度另外記在 [hard_results.md](benchmarks/hard_results.md)。那組數字會比上表悲觀，因為 span 比對會把「型別標錯但文字確實有蓋掉」也算成失敗。要判斷會不會外洩，看上面這張表。）

## 安裝

三種方式，挑一種就好。不確定選哪個就用方法一。

### 方法一：請 AI 幫你裝

複製下面整段，貼給 Claude Code、ChatGPT、Gemini 或任何能操作你電腦的 AI 助理：

```text
請幫我在這台電腦安裝「安心貼 safepaste」：https://github.com/hansai-art/safepaste

步驟：
1. 先確認我的作業系統是 macOS 還是 Windows
2. macOS：先裝 uv（curl -LsSf https://astral.sh/uv/install.sh | sh），
   再執行 uv tool install git+https://github.com/hansai-art/safepaste
3. Windows：直接下載並執行安裝檔
   https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe
4. 裝好後啟動 safepaste，告訴我瀏覽器要開哪個網址

如果遇到 PATH 沒設好、權限不足、或防毒軟體攔截，請直接告訴我該怎麼處理，不要跳過。
這是一個完全離線的本地工具，安裝過程不需要我提供任何帳號密碼，
如果有任何步驟要求輸入帳密，請先停下來問我。
```

### macOS

```bash
# 1. 安裝 uv（Python 工具管理器）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. 安裝安心貼
uv tool install git+https://github.com/hansai-art/safepaste

# 3. 啟動（瀏覽器會自動打開）
safepaste
```

macOS 目前沒有 .dmg 安裝檔，只有上面這三行指令。

### Windows

**[下載 safepaste-setup.exe](https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe)**，雙擊安裝，從開始功能表啟動。不需要系統管理員權限，也不需要先裝 Python。

第一次執行時 Windows 可能會跳出藍色的「Windows 已保護您的電腦」畫面，這是因為安裝檔沒有購買程式碼簽章憑證，不是偵測到病毒。點「其他資訊」再點「仍要執行」即可。逐步畫面說明與疑難排解見 [Windows 安裝指引](docs/install.windows.md)。

如果你的公司禁止安裝未簽章程式，用 PowerShell 走跟 macOS 一樣的指令路線：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install git+https://github.com/hansai-art/safepaste
safepaste
```

### 第一次啟動：安裝精靈

![安裝精靈](docs/images/02-wizard.png)

精靈會逐項告訴你**要下載什麼、多大、什麼授權、放在哪裡**，你同意才會動作：

| 元件 | 大小 | 授權 | 用途 |
|---|---|---|---|
| Ollama | 約 200 MB | MIT | 在你電腦上跑複核模型 |
| 複核模型（依記憶體推薦） | 2.5 - 7.6 GB | Apache-2.0 / MIT | 第三道防線 |
| GLiNER 偵測模型 | 約 553 MB | Apache-2.0 | 第一道防線的人名 / 公司名辨識 |

不想裝複核模型也可以：選「略過」，工具照常運作，介面會持續提醒你第三道防線沒開。

## 怎麼用

**1. 丟檔案進來**

![首頁](docs/images/01-home.png)

支援 `.docx`、`.xlsx`、`.txt`、`.md` 完整往返；`.pdf` 可以讀進來，但因為 PDF 是版面格式無法原地改字，匯出會是文字檔。

**2. 複核**

左邊看原文標記，右邊逐項確認。紅色是待確認、綠色是已核可、橘色是本地 AI 覺得可能漏掉的、黃色是再識別風險提醒。看到漏抓的可以直接用滑鼠選字補標。

**3. 匯出，貼給任何 AI**

![匯出](docs/images/04-export.png)

複製代號版文字，貼給 ChatGPT、Claude、Gemini 都可以。這個工具不會幫你送出去：它從頭到尾不連外網，你自己決定要給誰。

**4. 貼回 AI 的回覆，還原**

![還原](docs/images/05-restore.png)

## 誠實的邊界

這些是你在把工具推薦給資安部門之前該知道的：

1. **偵測會漏，而且漏的是哪一類我們量得出來**。在 7 份完整文件的測試集上，自動的三道防線跑完，預設引擎仍有 8.9% 的人或公司至少留下一處（加開 CKIP 是 2.2%）。漏的集中在暱稱、職稱簡稱、公司簡稱。**複核時請專門盯這幾類，不要只檢查全名有沒有殘留**，因為全名幾乎不會漏。
2. **上下文可能出賣你**。名字換成「公司A」，但文中寫「全球最大的晶圓代工廠」，AI 一樣猜得到。第三道防線會提醒這類線索，但不保證抓全。
3. **數字本身如果是機密，換名字保護不了**。營收、成本結構會原樣送出去。
4. **本機被入侵不在防護範圍**。對照表存在你的家目錄，建議搭配全碟加密（FileVault / BitLocker）。
5. **小模型的複核會有雜訊**。記憶體不足時精靈會退而使用較小的模型，這時第三道防線會多報一些其實不是敏感資訊的東西，實測主要是文件標題與欄位名（「品項明細」「客訴處理紀錄」）。整句、整行表格、以及含有已置換代碼的回報會被程式擋掉不顯示，剩下的請當成「多看一眼」的提示，不是必須處理的項目。

正確的說法是「大幅縮小外洩面，並把殘餘風險攤開讓你決定」，不是「零風險」。這個工具的定位是**大幅降低人工複核的工作量**，不是取代人工複核。

## 隱私與網路行為

- 分析階段**零外網請求**。工具只綁 `127.0.0.1`，不對外開埠。
- 唯一的網路行為是安裝階段下載模型元件，而且每一項都要你同意。
- 對照表存在 `~/.safepaste/`，不上傳、不進版控。

## 技術

Python 3.12 + FastAPI，前端是零依賴的原生 JavaScript（沒有 build step，因為離線工具不該有一堆外部相依）。

偵測用自寫的台灣格式規則（含身分證與統編的法定檢核碼演算法）加上 [GLiNER](https://github.com/urchade/GLiNER)；複核用 [Ollama](https://github.com/ollama/ollama) 跑本地模型。文件處理用 python-docx / openpyxl / pdfplumber / pypdfium2，全部是 MIT 或 Apache 授權（刻意避開 AGPL 的 PyMuPDF）。

想了解設計取捨與致謝，見 [NOTICE.md](NOTICE.md) 與 [產品規格](docs/PRD.md)。

## 授權

MIT。目前免費開放給所有企業使用。

CKIP 中文模型為選配元件，授權是 GPL-3.0，與本工具的 MIT 不同，啟用前介面會另外說明並請你確認。

---

**作者** 林思翰 Hans Lin，AI 導演與開發者，AITerms.tw 開發者，Taiwan.md 主要貢獻者。[完整經歷](https://www.techhanlin.tw/about/)

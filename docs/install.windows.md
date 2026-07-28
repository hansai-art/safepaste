# Windows 安裝指引（v0.2）

有兩條路：**方式 A 下載安裝檔**（推薦，不需要懂技術），**方式 B 用指令安裝**（公司禁止安裝未簽章程式時走這條）。兩條路裝出來的東西一樣。

---

## 方式 A：下載安裝檔（推薦）

### 1. 下載

**[safepaste-setup.exe](https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe)**（約 48 MB）

### 2. 雙擊執行，可能會看到藍色警告畫面

Windows 會跳出「**Windows 已保護您的電腦**」。這不是偵測到病毒，是因為這個安裝檔沒有購買程式碼簽章憑證（一年數百美元，這個免費工具目前沒有買）。

處理方式：點畫面上的「**其他資訊**」，下面會出現「**仍要執行**」按鈕，點它。

不放心的話，可以先核對檔案的 SHA-256，與 [release 頁面](https://github.com/hansai-art/safepaste/releases/latest)上標示的值比對：

```powershell
Get-FileHash .\safepaste-setup.exe -Algorithm SHA256
```

### 3. 按完安裝精靈

安裝位置預設在你自己的使用者資料夾底下，**不需要系統管理員權限**，公司電腦沒給你管理員帳號也裝得起來。

### 4. 從開始功能表啟動「安心貼 safepaste」

會跳出一個黑色的主控台視窗（那是正常的，它印出本機網址，出問題時回報 issue 要附上裡面的訊息），接著瀏覽器自動打開 `http://127.0.0.1:8632`。

**這個視窗關掉工具就停了**，用完再關。

### 5. 接著做第一次啟動的安裝精靈

見下方「[安裝精靈會做的事](#安裝精靈會做的事)」。

---

## 方式 B：用指令安裝

適用於公司政策禁止執行未簽章安裝檔的情況。

> ⚠️ 狀態說明：安裝精靈的自動化流程（下載官方 `OllamaSetup.exe`、開啟安裝視窗、偵測安裝路徑、啟動 `ollama serve`）已依官方文件與原始碼查證寫成，並有單元測試覆蓋每個程式碼路徑（見 `tests/unit/test_wizard_install.py`），但**沒有 Windows 機器可以實機跑過**，以下未逐步驗證：
> - `OllamaSetup.exe` 實際彈出的安裝精靈畫面、按鈕文字、跳出視窗的時間點
> - Windows SmartScreen / 防毒軟體對本工具下載行為與 Ollama 安裝程式本身的實際攔截與提示措辭
> - `%LOCALAPPDATA%\Programs\Ollama\ollama.exe` / `%ProgramFiles%\Ollama\ollama.exe` 兩個偵測路徑是否涵蓋所有 Ollama 版本的實際安裝位置
> - `ollama.exe serve` 用 `CREATE_NO_WINDOW` 背景啟動後，工作管理員 / 工作列的實際顯示行為
>
> 遇到問題請開 GitHub Issue，並附上安裝精靈卡住的畫面截圖與 `safepaste` 主控台輸出。
>
> **已經在 Windows 上驗證過的部分**（每次打包都會自動重跑，見 `.github/workflows/build-windows.yml`）：安裝檔在 Windows 上建置成功、建出來的 `safepaste.exe` 能啟動、能回應 `/api/health`、能送出前端頁面與正體中文語系檔，且偵測引擎 onnxruntime 確實包在安裝檔裡。上面那四項未驗證的都與 **Ollama 安裝流程與系統提示措辭**有關，與工具本身能不能跑無關。

### 1. 安裝 uv（Python 工具管理器）

開啟 PowerShell（不需系統管理員），執行：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. 安裝安心貼 safepaste

```powershell
uv tool install git+https://github.com/hansai-art/safepaste
```

若提示 PATH 未包含工具目錄，執行 `uv tool update-shell` 後重開 PowerShell。

### 3. 啟動

```powershell
safepaste
```

瀏覽器會自動開啟 `http://127.0.0.1:8632`，依畫面上的安裝精靈操作。

---

## 需求

- Windows 10/11（64-bit）
- 記憶體 8 GB 以上（LLM 複核建議 16 GB）
- 磁碟空間：工具本體 < 100 MB、NER 模型約 553 MB、複核模型 2.5 GB（phi4-mini）到 7.6 GB（gemma4:12b）

## 安裝精靈會做的事

精靈會逐項列出並徵求同意後下載：

- **Ollama**（MIT 授權）：按下「安裝」後，精靈自動從 GitHub 官方 release 下載
  `OllamaSetup.exe` 到暫存資料夾，下載完立刻自動開啟安裝視窗（不需要你自己去官網點
  下載連結）。**這一步需要你手動操作**：Ollama 官方安裝程式沒有經查證可信的靜默安裝
  參數（見下方「為什麼不用靜默安裝」），所以視窗跳出來後，請自己按過安裝精靈的步驟
  （通常是「Install」→ 等待跑完），裝完後回到 safepaste 頁面按「我裝好了」，精靈會
  重新偵測是否裝好，裝好就自動繼續下一步
- **複核模型**（依你的記憶體自動推薦）：透過 Ollama 自動下載
- **NER 偵測模型** GLiNER multi（Apache-2.0，約 553 MB）：自動下載

拒絕安裝 Ollama 也能使用：第三道防線（LLM 複核）會停用，介面會持續顯示降級警示。

## 為什麼不用靜默安裝

官方文件（<https://docs.ollama.com/windows>）只記載 `OllamaSetup.exe /DIR="路徑"` 可
自訂安裝位置，並說明安裝「installs in your account without requiring Administrator
rights」；沒有任何段落提到 `/SILENT`、`/VERYSILENT` 等靜默安裝參數。安裝程式本身用
Inno Setup 打包（因為支援 Inno Setup 標準的 `/DIR=` 參數），Inno Setup 框架理論上通用
支援這些靜默旗標，但 GitHub 上有已知未解的 issue
（[ollama/ollama#7969](https://github.com/ollama/ollama/issues/7969)）回報：用這些旗標
做系統管理員情境安裝時，會出現「檔案裝到 Program Files，但登錄檔與開始選單項目仍侷限
在使用者範圍」的問題。因為我們沒有 Windows 機器可以實測「靜默安裝到底有沒有真的裝
好」，寧可讓你自己按過安裝精靈、眼見為憑，也不要用未經驗證的旗標換來「看起來裝完但
其實半殘」的結果。

## 已知差異（相對 macOS）

- Ollama 安裝的「開啟安裝視窗、手動按過精靈」這一步無法跳過（macOS 版可全自動解壓
  安裝，不需要任何點擊）
- 首次啟動安裝程式或 safepaste 本機 server 時，Windows SmartScreen 可能跳出「Windows
  已保護您的電腦」提示（因為執行檔案的發布者尚未累積足夠的信任分數）。若你信任來源
  （GitHub 官方 release / 本工具原始碼），點「其他資訊」→「仍要執行」即可
- 防毒軟體可能對首次啟動的本機 server 提示，允許「僅限私人網路」即可（工具只綁
  127.0.0.1）

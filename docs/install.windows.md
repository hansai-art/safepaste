# Windows 安裝指引（v0.1）

> ⚠️ 狀態說明：v0.1 的自動化流程在 macOS 上完成完整實測；Windows 步驟依官方文件撰寫，尚未逐步實測。遇到問題請開 GitHub Issue。

## 需求

- Windows 10/11（64-bit）
- 記憶體 8 GB 以上（LLM 複核建議 16 GB）
- 磁碟空間：工具本體 < 100 MB、NER 模型約 350 MB、複核模型 2.5 GB（phi4-mini）到 7.6 GB（gemma4:12b）

## 步驟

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

### 4. 安裝精靈會做的事

精靈會逐項列出並徵求同意後下載：

- **Ollama**（MIT 授權）：精靈提供官方 `OllamaSetup.exe` 下載連結，雙擊安裝（不需系統管理員權限），完成後回到精靈按「繼續」
- **複核模型**（依你的記憶體自動推薦）：透過 Ollama 自動下載
- **NER 偵測模型** GLiNER multi（Apache-2.0，約 350 MB）：自動下載

拒絕安裝 Ollama 也能使用：第三道防線（LLM 複核）會停用，介面會持續顯示降級警示。

## 已知差異（相對 macOS）

- Ollama 安裝一步需要手動雙擊（macOS 版可全自動解壓）
- 防毒軟體可能對首次啟動的本機 server 提示，允許「僅限私人網路」即可（工具只綁 127.0.0.1）

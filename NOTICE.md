# 第三方致謝與授權聲明（Attribution）

安心貼 safepaste 主體採 MIT 授權。以下專案提供了設計參考或演算法依據，特此致謝：

## 設計參考（未複製程式碼即標註者為概念參考）

- **Microsoft Presidio**（MIT，現由 data-privacy-stack 社群治理）：`PatternRecognizer` / `RecognizerResult` / `validate_result` 的介面設計是本專案 `detect/regex/recognizers.py` 的藍本。https://github.com/data-privacy-stack/presidio
- **LLM Guard**（MIT，protectai，已封存）：Anonymize / Vault / Deanonymize 三段式流程與可插拔 recognizer 設定的概念參考。https://github.com/protectai/llm-guard
- **LangChain PresidioReversibleAnonymizer**（MIT）：可持久化 mapping（save/load JSON）的設計參考。https://python.langchain.com/api_reference/experimental/data_anonymizer/
- **danyuchn/pii-guard**（MIT）：台灣個資格式（身分證/統編/手機）regex 樣式與「LLM 只做偵測輔助、替換還原由程式碼負責」設計原則的先行者。https://github.com/danyuchn/pii-guard
- **enylin/taiwan-id-validator**（MIT）：台灣身分證字號與統一編號檢核碼演算法的實作參考。https://github.com/enylin/taiwan-id-validator

## 執行期元件（使用者安裝時另行下載）

- Ollama（MIT）https://github.com/ollama/ollama
- Google Gemma 4 模型（Apache-2.0）
- Microsoft Phi-4-mini 模型（MIT）
- GLiNER multi v2.1（Apache-2.0，urchade/GLiNER 與 onnx-community ONNX 轉換）https://github.com/urchade/GLiNER
- CKIP Transformers bert-base-chinese-ner（**GPL-3.0**，中央研究院 CKIP Lab）：選配元件，預設不安裝；啟用前 UI 顯示授權說明並取得同意。本專案不連結（link）其程式碼套件，僅於使用者同意後由使用者機器下載模型權重。https://huggingface.co/ckiplab/bert-base-chinese-ner

## 學術依據

- PAPILLON: Privacy-Conscious Delegation（arXiv 2410.17127）
- AURA: LLM Anonymization Against Agentic Re-Identification（arXiv 2605.30848）

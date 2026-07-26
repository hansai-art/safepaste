# NER Benchmark（繁體中文商業文件）

用來客觀評測兩個 NER 引擎（GLiNER multilingual vs CKIP BERT）在繁體中文商業文件上辨識 `PERSON` / `ORG` / `LOCATION` 的能力。評測結果決定產品的**預設 NER 引擎**，並寫進專案 README。

> **內容全為虛構。** 所有公司名與人名皆為虛構（貌似真實但不存在的名字，如「宏泰精密」「立詠科技」）；地名使用真實台灣地名（台中市、新竹科學園區等），因地名本身非機密。

## 檔案

| 檔案 | 說明 |
|---|---|
| `golden_set/zh_tw_golden.jsonl` | 120 句人工標註 golden set（143 個實體） |
| `golden_set/validate_golden.py` | 格式與標註一致性驗證器 |

## 格式

每行一個 JSON object：

```json
{"id": "g001", "text": "宏泰精密工業股份有限公司於上月完成新一輪增資，資本額達八億元。", "entities": [{"start": 0, "end": 12, "type": "ORG"}], "category": "org_full"}
```

- `type` 限 `PERSON` / `ORG` / `LOCATION`
- `start` / `end` 為 Python 字元偏移（半開區間），`text[start:end]` 即為實體字串
- `category` 為輔助欄位，僅供驗證器對照分佈與 per-category 分析用；benchmark runner 只需讀 `id` / `text` / `entities`
- 同一實體字串在句中多次出現時，逐一標註

### 標註慣例

- 公司全名含「股份有限公司」尾綴整段標 `ORG`；簡稱（宏泰、立詠）單獨標 `ORG`
- 職稱+姓（林經理、王董）整段標 `PERSON`
- 英文名+中文姓（David 張、Amy Lin）整段標 `PERSON`
- 中英混排單位名（TechCorp 台灣分公司、宏泰 Precision）整段標一個 `ORG`，內含的地區詞不另標 `LOCATION`
- 公司名內含地名（竹北精機股份有限公司）整段標 `ORG`，地名不另標
- 行政區全名（台中市西屯區）與具名園區（新竹科學園區）整段標 `LOCATION`

## 分佈（120 句）

| 分類 | 句數 | 測什麼 |
|---|---|---|
| 公司全名（含股份有限公司尾綴） | 20 | 長 ORG span 完整邊界 |
| 公司簡稱 | 15 | 二字簡稱能否被抓到 |
| 全名+簡稱同句 | 5 | 同句兩個 span、簡稱不被全名吃掉 |
| 三字人名 | 15 | 基本盤 |
| 二字人名 | 5 | 短人名 |
| 職稱+姓（林經理、王董） | 10 | 假名化實務最常見的指涉形式 |
| 英文名+中文姓（David 張、Amy Lin） | 5 | 中英混排人名 |
| 中英混排公司（TechCorp 台灣分公司） | 8 | 跨語言 ORG span |
| 台灣地名/園區 | 10 | LOCATION 基本盤 |
| 多實體句（3+ 實體） | 10 | 密集實體不漏抓 |
| 無實體句 | 10 | 誤報率（純數字/產品/流程描述） |
| 邊界陷阱 | 7 | 公司名含地名、人名是常見詞（高明、白露）、三字股票式簡稱（亞創電） |

實體數：PERSON 52、ORG 74、LOCATION 17，共 143。

## 驗證

```bash
python3 benchmarks/golden_set/validate_golden.py
```

逐條檢查：JSON 可 parse、offsets 合法且 `text[start:end]` 非空非空白、實體不重疊、type 合法、id 唯一、句長 15-80 字、分佈符合目標表。全過 exit 0，任何錯誤 exit 1 並列出錯誤清單。修改 golden set 後必跑。

## 決策規則（佔位）

依 `run_ner_benchmark.py`（M6a 後半，尚未實作）輸出的 per-type F1 決定預設引擎：

- 總體與 per-type F1 較高者為預設引擎
- **ORG F1 差距 > 10 分則品質優先**（商業文件假名化的主要洩漏風險是公司名，ORG 表現優先於速度/模型大小考量）

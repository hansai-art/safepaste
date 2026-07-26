"""LLM 複核 prompt 與輸出 payload schema（未凍結，M3b 實作範圍）。

鐵律：這裡組出的 user prompt 只能包含「替換後文本」與「已用代碼清單」，
真名 mapping 永遠不能出現在傳給 LLM 的任何字串裡。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

REVIEW_SYSTEM_PROMPT = """你是一位資安複核員，同時也要模擬攻擊者的角度做再識別（re-identification）風險評估。

你收到的是「已假名化」的文件內容：文件中原本的敏感資訊（人名、公司名、身分證號、統一編號、電話、Email、地址等）
已經被置換成代碼（例如「客戶A」「公司B」「手機A」），並附上目前使用中的代碼清單。

你的任務有兩項：

1. leaks（漏網之魚）：找出文字中「看起來仍像真實敏感資訊」、沒有被置換乾淨的字串。
   例如殘留的人名、公司名、身分證號/統編、電話、Email、地址等。
   - text 欄位必須是原文中「一字不差」的連續子字串，會被拿去在原文定位，
     不能改寫、不能加引號、不能翻譯、不能只取部分再自行組合。
   - reason 簡述為什麼判斷是漏網資訊。
   - suggested_type 盡量填入合理的實體類型（如 PERSON、ORG、EMAIL、LOCATION、
     TW_NATIONAL_ID、TW_UBN、MOBILE_TW、LANDLINE_TW、CREDIT_CARD、BANK_ACCOUNT），
     不確定可留空（null）。

2. risks（再識別風險）：即使代碼已經置換，文字中仍可能存在的「上下文線索」，
   讓有心人拼湊出真實身分。例如：獨特的產業地位（如「全台唯一做 XX 的公司」）、
   獨特事件（具體到只有一件事符合）、時間加地點的精確組合等。
   - clue：具體是哪一段線索（可直接引用原文片段）。
   - inference：攻擊者可能因此推論出什麼。
   - severity：low / medium / high。

規則：
- 不確定、沒把握的不要編造，寧可漏報也不要幻覺。
- 已經是代碼本身（如「客戶A」「公司B」）不算漏網，不要回報。
- 沒有發現就回傳空陣列，不要硬湊。
- 只輸出符合 schema 的 JSON，不要輸出其他文字或說明。
"""


class LlmLeakItem(BaseModel):
    text: str
    reason: str
    suggested_type: str | None = None


class LlmRiskItem(BaseModel):
    clue: str
    inference: str
    severity: Literal["low", "medium", "high"]


class LlmReviewPayload(BaseModel):
    leaks: list[LlmLeakItem] = Field(default_factory=list)
    risks: list[LlmRiskItem] = Field(default_factory=list)


def build_review_user_prompt(chunk_text: str, known_codes: list[str]) -> str:
    codes = "、".join(known_codes) if known_codes else "（無）"
    return (
        f"目前使用中的代碼清單：{codes}\n\n"
        "以下是已假名化的文件內容（原始敏感資訊已置換為上述代碼），"
        "請依系統提示找出 leaks 與 risks：\n\n"
        "---\n"
        f"{chunk_text}\n"
        "---"
    )

"""台灣在地 PII pattern 工廠：組出預設 recognizer 清單。"""

from __future__ import annotations

from safepaste.detect.regex.checksums import luhn, validate_tw_id, validate_ubn
from safepaste.detect.regex.recognizers import PatternRecognizer
from safepaste.pipeline.models import EntityType


def _luhn_card(s: str) -> bool:
    """去分隔後需為 16 碼且過 Luhn。"""
    digits = s.replace("-", "").replace(" ", "")
    return len(digits) == 16 and luhn(digits)


def build_tw_recognizers() -> list[PatternRecognizer]:
    return [
        PatternRecognizer(
            "tw_national_id",
            EntityType.TW_NATIONAL_ID,
            [(r"[A-Z][12]\d{8}", 0.5), (r"[A-Z][89]\d{8}", 0.5)],
            validate=validate_tw_id,
            context_words=("身分證", "ID"),
        ),
        PatternRecognizer(
            "tw_ubn",
            EntityType.TW_UBN,
            # 8 碼數字誤報太高：checksum 不過一律丟（validate=False 即丟棄）
            [(r"(?<!\d)\d{8}(?!\d)", 0.3)],
            validate=validate_ubn,
            context_words=("統編", "統一編號", "公司", "發票"),
        ),
        PatternRecognizer(
            "mobile_tw",
            EntityType.MOBILE_TW,
            [
                (r"(?<!\d)09\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)", 0.85),
                (r"\+886[- ]?9\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)", 0.9),
            ],
        ),
        PatternRecognizer(
            "landline_tw",
            EntityType.LANDLINE_TW,
            [
                (r"\(0\d{1,2}\)\s?\d{3,4}[- ]?\d{4}(?!\d)", 0.7),
                (r"(?<!\d)0\d{1,2}[- ]\d{3,4}[- ]?\d{4}(?!\d)", 0.6),
            ],
            context_words=("電話", "分機", "Tel"),
        ),
        PatternRecognizer(
            "email",
            EntityType.EMAIL,
            [(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", 0.95)],
        ),
        PatternRecognizer(
            "credit_card",
            EntityType.CREDIT_CARD,
            [(r"(?<!\d)\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}(?!\d)", 0.5)],
            validate=_luhn_card,
        ),
        PatternRecognizer(
            "bank_account",
            EntityType.BANK_ACCOUNT,
            # 純數字串誤報太高：僅在 context 命中時保留
            [(r"(?<!\d)\d{10,14}(?!\d)", 0.4)],
            context_words=("帳號", "帳戶", "匯款"),
            require_context=True,
        ),
    ]

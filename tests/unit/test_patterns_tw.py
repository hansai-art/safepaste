"""台灣 PII pattern 測試：正例 + 假陽性防守 + span 偏移。"""

from safepaste.detect.regex.patterns_tw import build_tw_recognizers
from safepaste.pipeline.models import Detection, EntityType


def detect_all(text: str) -> list[Detection]:
    out: list[Detection] = []
    for recognizer in build_tw_recognizers():
        out.extend(recognizer.detect("b0", text))
    return out


def by_type(text: str, etype: EntityType) -> list[Detection]:
    return [d for d in detect_all(text) if d.entity_type == etype]


class TestTwNationalId:
    def test_old_style_with_context(self):
        text = "身分證字號 A123456789 已建檔"
        dets = by_type(text, EntityType.TW_NATIONAL_ID)
        assert len(dets) == 1
        det = dets[0]
        assert det.span.text == "A123456789"
        assert det.checksum_valid is True
        assert det.score == 1.0  # 0.99 + context 0.1，上限 1.0

    def test_new_style(self):
        dets = by_type("編號A800000005核可", EntityType.TW_NATIONAL_ID)
        assert len(dets) == 1
        assert dets[0].score == 0.99  # 無 context

    def test_bad_checksum_dropped(self):
        assert by_type("號碼 A123456788 待查", EntityType.TW_NATIONAL_ID) == []


class TestTwUbn:
    def test_valid_with_context(self):
        dets = by_type("公司統編 04595257 登記在案", EntityType.TW_UBN)
        assert len(dets) == 1
        assert dets[0].span.text == "04595257"
        assert dets[0].checksum_valid is True

    def test_valid_without_context_kept(self):
        # checksum 通過但附近無 context word：仍保留（score 停在 0.99）
        dets = by_type("編號 04595257 待查", EntityType.TW_UBN)
        assert len(dets) == 1
        assert dets[0].score == 0.99

    def test_invoice_number_bad_checksum_dropped(self):
        # 假陽性防守：checksum 不過的 8 碼（如發票號碼）即使有「發票」context 也不標
        assert by_type("發票號碼 12345678 已開立", EntityType.TW_UBN) == []

    def test_date_not_flagged(self):
        assert by_type("會議日期 20260727 於台北", EntityType.TW_UBN) == []

    def test_embedded_in_longer_digits_dropped(self):
        assert by_type("卡號 0459525712 末四碼", EntityType.TW_UBN) == []


class TestMobileTw:
    def test_dashed(self):
        dets = by_type("手機 0912-345-678 可聯絡", EntityType.MOBILE_TW)
        assert len(dets) == 1
        assert dets[0].span.text == "0912-345-678"

    def test_bare(self):
        dets = by_type("請撥0987654321洽詢", EntityType.MOBILE_TW)
        assert [d.span.text for d in dets] == ["0987654321"]

    def test_intl_886_format(self):
        text = "海外請撥 +886-912-345-678 聯絡"
        dets = by_type(text, EntityType.MOBILE_TW)
        assert len(dets) == 1
        assert dets[0].span.text == "+886-912-345-678"

    def test_intl_886_space_format(self):
        dets = by_type("撥 +886 912 345 678 即可", EntityType.MOBILE_TW)
        assert len(dets) == 1
        assert dets[0].span.text == "+886 912 345 678"


class TestLandlineTw:
    def test_paren_format(self):
        dets = by_type("電話 (02) 2712-3456 分機 88", EntityType.LANDLINE_TW)
        assert len(dets) == 1
        assert dets[0].span.text == "(02) 2712-3456"

    def test_dashed_format(self):
        dets = by_type("Tel: 04-2358-5678", EntityType.LANDLINE_TW)
        assert len(dets) == 1
        assert dets[0].span.text == "04-2358-5678"

    def test_mobile_not_matched_as_landline(self):
        assert by_type("手機 0912-345-678", EntityType.LANDLINE_TW) == []


class TestEmail:
    def test_standard(self):
        dets = by_type("來信 user.name+tag@example.com.tw 即可", EntityType.EMAIL)
        assert len(dets) == 1
        assert dets[0].span.text == "user.name+tag@example.com.tw"


class TestCreditCard:
    def test_valid_luhn(self):
        dets = by_type("卡號 4111-1111-1111-1111 有效", EntityType.CREDIT_CARD)
        assert len(dets) == 1
        assert dets[0].checksum_valid is True

    def test_bad_luhn_dropped(self):
        assert by_type("卡號 4111-1111-1111-1112", EntityType.CREDIT_CARD) == []


class TestBankAccount:
    def test_with_context(self):
        dets = by_type("匯款帳號：12345678901234（測試銀行）", EntityType.BANK_ACCOUNT)
        assert len(dets) == 1
        assert dets[0].span.text == "12345678901234"

    def test_without_context_dropped(self):
        assert by_type("序號 12345678901234 已登錄", EntityType.BANK_ACCOUNT) == []

    def test_date_not_flagged(self):
        # 假陽性防守：日期 20260727 不被當帳號（8 碼不在 10-14 範圍，也無 context）
        assert by_type("日期 20260727 排程", EntityType.BANK_ACCOUNT) == []
        assert by_type("帳號建立日期 20260727", EntityType.BANK_ACCOUNT) == []


class TestSpanOffsets:
    def test_all_spans_match_slices(self):
        text = (
            "備忘：王君（身分證 A123456789）手機 0912-345-678，統編 04595257，"
            "電話 (02) 2712-3456，email: test@example.tw，"
            "匯款帳號：12345678901234，卡號 4111-1111-1111-1111。"
        )
        dets = detect_all(text)
        assert len(dets) >= 7
        for det in dets:
            assert det.span.text == text[det.span.start : det.span.end]

"""checksum 純函式測試。

測試向量由演算法自產並經手算驗證：
A123456789 → 字母 A=10 → 1*1 + 0*9 = 1；12345678 權重 8..1 = 120；檢查碼 9*1 = 9；
總和 130 % 10 == 0。
04595257 → 各位乘積十位+個位 = 0+8+5+9+5+4+2+7 = 40，40 % 5 == 0。
"""

import pytest

from safepaste.detect.regex.checksums import luhn, validate_tw_id, validate_ubn


class TestValidateTwId:
    @pytest.mark.parametrize(
        "value",
        [
            "A123456789",  # 手算基準例（總和 130）
            "B123456780",  # B=11 → 10 + 120 + 0 = 130
            "I123456781",  # I=34 → 39 + 120 + 1 = 160（區碼特殊值）
            "O123456782",  # O=35 → 48 + 120 + 2 = 170（區碼特殊值）
            "W123456789",  # W=32 → 21 + 120 + 9 = 150（非連號區碼）
            "Z123456780",  # Z=33 → 30 + 120 + 0 = 150
            "F135792464",  # F=15 → 46 + 150 + 4 = 200
            "A234567893",  # 第二碼 2（女性）→ 1 + 156 + 3 = 160
        ],
    )
    def test_old_style_valid(self, value):
        assert validate_tw_id(value)

    @pytest.mark.parametrize(
        "value",
        [
            "A800000005",  # 新式 8 開頭 → 65 + 5 = 70
            "A987654329",  # 新式 9 開頭 → 241 + 9 = 250
        ],
    )
    def test_new_style_valid(self, value):
        assert validate_tw_id(value)

    @pytest.mark.parametrize(
        "value",
        [
            "A123456788",  # 錯檢查碼
            "A800000004",  # 新式錯檢查碼
            "A12345678",  # 長度不足
            "A1234567890",  # 長度過長
            "",  # 空字串
            "a123456789",  # 小寫字母
            "A323456789",  # 第二碼非 1/2/8/9
            "AB23456789",  # 非法字元
            "A12345678９",  # 全形數字
        ],
    )
    def test_invalid(self, value):
        assert not validate_tw_id(value)


class TestValidateUbn:
    @pytest.mark.parametrize(
        "value",
        [
            "04595257",  # 手算基準例（總和 40）
            "24565463",  # 總和 37 + 3 = 40
        ],
    )
    def test_valid(self, value):
        assert validate_ubn(value)

    @pytest.mark.parametrize(
        "value",
        [
            "12345670",  # 總和 34，第 7 碼 = 7 → (34+1) % 5 == 0
            "40000075",  # 總和 19，第 7 碼 = 7 → (19+1) % 5 == 0
        ],
    )
    def test_seventh_digit_seven_special(self, value):
        assert validate_ubn(value)

    @pytest.mark.parametrize(
        "value",
        [
            "12345678",  # 總和 42，第 7 碼雖為 7 但 43 % 5 != 0
            "04595259",  # 錯檢查碼（總和 42）
            "0459525",  # 長度 7
            "045952571",  # 長度 9
            "0459525a",  # 非法字元
            "",  # 空字串
            "20260727",  # 日期格式的 8 碼
        ],
    )
    def test_invalid(self, value):
        assert not validate_ubn(value)


class TestLuhn:
    @pytest.mark.parametrize("value", ["4111111111111111", "79927398713"])
    def test_valid(self, value):
        assert luhn(value)

    @pytest.mark.parametrize(
        "value",
        [
            "4111111111111112",  # 錯檢查碼
            "411111111111111a",  # 非法字元
            "",  # 空字串
            "1234",  # 檢查不過的短號
        ],
    )
    def test_invalid(self, value):
        assert not luhn(value)

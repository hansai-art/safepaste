"""台灣法定號碼 checksum 驗證（純函式、零依賴）。

演算法依台灣官方公開規格實作（參考 enylin/taiwan-id-validator 的公開演算法）。
"""

from __future__ import annotations

_DIGITS = set("0123456789")

# 身分證首字母轉數字表（官方區碼表）
_LETTER_VALUES = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16, "H": 17,
    "I": 34, "J": 18, "K": 19, "L": 20, "M": 21, "N": 22, "O": 35, "P": 23,
    "Q": 24, "R": 25, "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30,
    "Y": 31, "Z": 33,
}  # fmt: skip


def _all_digits(s: str) -> bool:
    return bool(s) and all(ch in _DIGITS for ch in s)


def validate_tw_id(s: str) -> bool:
    """驗證身分證字號（第二碼 1/2）與新式外來人口統一證號（第二碼 8/9）。

    權重：字母十位 *1、個位 *9，後續 8 碼權重 8..1，檢查碼 *1，總和 mod 10 == 0。
    """
    if len(s) != 10 or s[0] not in _LETTER_VALUES or not _all_digits(s[1:]):
        return False
    if s[1] not in "1289":
        return False
    value = _LETTER_VALUES[s[0]]
    total = (value // 10) * 1 + (value % 10) * 9
    weights = (8, 7, 6, 5, 4, 3, 2, 1, 1)
    total += sum(int(ch) * w for ch, w in zip(s[1:], weights, strict=True))
    return total % 10 == 0


def validate_ubn(s: str) -> bool:
    """驗證統一編號（8 碼）。

    權重 1,2,1,2,1,2,4,1，各乘積十位 + 個位相加；sum % 5 == 0 通過。
    第 7 碼為 7 時（乘積 28 → 10 的歧義），(sum + 1) % 5 == 0 亦通過（2023 新制除數 5）。
    """
    if len(s) != 8 or not _all_digits(s):
        return False
    weights = (1, 2, 1, 2, 1, 2, 4, 1)
    total = 0
    for ch, w in zip(s, weights, strict=True):
        product = int(ch) * w
        total += product // 10 + product % 10
    if total % 5 == 0:
        return True
    return s[6] == "7" and (total + 1) % 5 == 0


def luhn(s: str) -> bool:
    """Luhn 檢查（信用卡等）。"""
    if not _all_digits(s):
        return False
    total = 0
    for i, ch in enumerate(reversed(s)):
        digit = int(ch)
        if i % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0

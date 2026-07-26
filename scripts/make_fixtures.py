"""產生合成 fixture：synthetic_zh.txt + synthetic_zh.entities.json。

跑一次後把產物 commit。所有公司 / 人名 / 號碼皆為虛構；
統編與身分證由 checksums.py 演算法迭代生成合法檢查碼後寫死進檔案。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from safepaste.detect.regex.checksums import validate_tw_id, validate_ubn

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def with_check_digit(prefix: str, validator: Callable[[str], bool]) -> str:
    """迭代 0-9 找出讓 validator 通過的檢查碼。"""
    for digit in "0123456789":
        candidate = prefix + digit
        if validator(candidate):
            return candidate
    raise ValueError(f"找不到合法檢查碼：{prefix}")


def build_memo(tw_id: str, ubn: str) -> str:
    return f"""宏發精密工業股份有限公司 內部備忘錄
文件編號：HF-MEMO-2026-031
主旨：2026 年第三季雲端 AI 導入評估與供應商洽談
日期：2026 年 7 月 27 日

一、背景說明
宏發精密工業股份有限公司（以下簡稱宏發精密）自 2024 年啟動數位轉型，
現正評估將部分文件流程導入雲端 AI 服務。
本案由營運長王測明主導，資訊部經理林測芳協同執行，
行政專員陳測宏負責文件彙整與會議紀錄。

二、公司基本資料
公司統編：{ubn}
登記地址：測隆工業區創新路 88 號
代表號：(04) 2358-1234
傳真：04-2358-5678

三、聯絡窗口
1. 王測明（營運長）
   手機：0912-345-678
   信箱：ceming.wang@example.com.tw
2. 林測芳（資訊部經理）
   手機：0987-654-321
   市話：(02) 2712-3456 分機 88
3. 陳測宏（行政專員，身分證字號 {tw_id}，供差旅保險投保使用）

四、付款與帳務資訊
匯款帳號：12345678901234（測試商業銀行）
公司採購卡號：4111-1111-1111-1111
發票由陳測宏統一收發。

五、營運數據摘要
2025 年全年營收新台幣 3.2 億元，毛利率 24%。
2026 年上半年營收 1.9 億元，較去年同期成長 12%。
前五大客戶營收占比 58%，集中度偏高。
宏發精密目前員工數 186 人，其中研發人員 42 人。

六、後續行動
1. 8 月上旬由王測明與林測芳共同主持供應商說明會。
2. 陳測宏於會後三日內寄出會議紀錄。
3. 資訊部評估報告預計 9 月 15 日前提交。

本備忘錄僅供內部使用，請勿外流。
"""


ENTITIES = {
    "宏發精密工業股份有限公司": "ORG",
    "宏發精密": "ORG",
    "王測明": "PERSON",
    "林測芳": "PERSON",
    "陳測宏": "PERSON",
    "測隆工業區": "LOCATION",
}


def main() -> int:
    tw_id = with_check_digit("F13579246", validate_tw_id)
    ubn = with_check_digit("2456546", validate_ubn)
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    txt_path = FIXTURES_DIR / "synthetic_zh.txt"
    txt_path.write_text(build_memo(tw_id, ubn), encoding="utf-8")

    entities_path = FIXTURES_DIR / "synthetic_zh.entities.json"
    entities_path.write_text(
        json.dumps(ENTITIES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"wrote {txt_path}（tw_id={tw_id} ubn={ubn}）")
    print(f"wrote {entities_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""擬真困難測試集產生器：5-8 份完整虛構繁中商業文件，含 entity_group 標註。

用途：現有 golden set（`benchmarks/golden_set/zh_tw_golden.jsonl`）是 120 句獨立短句，
量不出真實客戶文件（長文、表格、簡稱、暱稱、職稱變體）的 recall 掉多少。這支腳本產生
較難的擬真文件集，offsets 一律用程式（DocBuilder）算，不手數；統編 / 身分證用
`safepaste.detect.regex.checksums` 的合法檢核碼函式反推，確保寫入的號碼真的能過 checksum。

輸出：`benchmarks/hard_set/hard_documents.jsonl`

每行一個 JSON object：
    {
        "doc_id": "d1",
        "title": "...",
        "text": "...",
        "entities": [
            {"start": 0, "end": 3, "type": "PERSON", "entity_group": "d1-g1", "surface": "full"}
        ]
    }

`entity_group`：同一實體（人 / 公司）的所有指稱（全名 / 簡稱 / 暱稱 / 英文名 / 職稱+姓）
共用同一個 group id，評測時用來算「這個人的所有指稱有沒有全部被蓋住」。

`surface`：輔助欄位，標記這個 mention 屬於哪種寫法，供難度分析用（非 evaluator 必需欄位）：
    full            - 全名 / 公司全名
    abbrev          - 簡稱（公司簡稱、姓名截短）
    nickname        - 暱稱（老王、小陳、單名佳穎）
    title_surname   - 職稱+姓（林經理、王董）
    honorific       - 敬稱+姓（游先生、蘇小姐）
    eng_given       - 純英文名（David、Amy，不含中文姓）
    eng_mix         - 英文名+中文姓（David 張、Amy Lin）

至少 15% 的實體（entities 總數）屬於 abbrev / nickname / title_surname / honorific /
eng_given 這幾類（真實文件最容易漏掉的形式）；腳本結尾會自我檢查這個比例。

全部公司名 / 人名皆為虛構，不對應任何真實企業或真實人物。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from safepaste.detect.regex.checksums import validate_tw_id, validate_ubn  # noqa: E402

OUT = ROOT / "benchmarks" / "hard_set" / "hard_documents.jsonl"

VALID_TYPES = {
    "PERSON",
    "ORG",
    "LOCATION",
    "TW_UBN",
    "TW_NATIONAL_ID",
    "MOBILE_TW",
    "LANDLINE_TW",
    "EMAIL",
}

# 難度分析用的「簡稱／暱稱」surface 分類（見上方 docstring）。
ABBREV_SURFACES = {"abbrev", "nickname", "title_surname", "honorific", "eng_given"}

MIN_DOC_LEN = 400
MAX_DOC_LEN = 1200
MIN_ABBREV_RATIO = 0.15


def make_ubn(seed7: str) -> str:
    """回傳 seed7 + 一個能通過 validate_ubn 的檢查碼（8 碼統編）。"""
    if len(seed7) != 7 or not seed7.isdigit():
        raise ValueError(f"seed7 必須是 7 碼數字：{seed7!r}")
    for digit in "0123456789":
        candidate = seed7 + digit
        if validate_ubn(candidate):
            return candidate
    raise ValueError(f"找不到能通過 checksum 的統編：seed={seed7}")


def make_tw_id(letter: str, gender: str, seed7: str) -> str:
    """回傳 letter+gender+seed7 + 一個能通過 validate_tw_id 的檢查碼（10 碼身分證）。"""
    if gender not in "12":
        raise ValueError(f"gender 必須是 1 或 2：{gender!r}")
    if len(seed7) != 7 or not seed7.isdigit():
        raise ValueError(f"seed7 必須是 7 碼數字：{seed7!r}")
    prefix = f"{letter}{gender}{seed7}"
    for digit in "0123456789":
        candidate = prefix + digit
        if validate_tw_id(candidate):
            return candidate
    raise ValueError(f"找不到能通過 checksum 的身分證字號：prefix={prefix}")


class DocBuilder:
    """用「邊寫邊記位置」的方式組文件，offsets 由程式算，不靠事後 find() 猜。"""

    def __init__(self, doc_id: str, title: str) -> None:
        self.doc_id = doc_id
        self.title = title
        self._parts: list[str] = []
        self._pos = 0
        self.entities: list[dict] = []
        self._group_seq = 0

    def raw(self, s: str) -> DocBuilder:
        self._parts.append(s)
        self._pos += len(s)
        return self

    def group(self) -> str:
        """配發一個本文件內唯一的 entity_group id。"""
        self._group_seq += 1
        return f"{self.doc_id}-g{self._group_seq}"

    def ent(self, s: str, etype: str, group: str, surface: str) -> DocBuilder:
        if etype not in VALID_TYPES:
            raise ValueError(f"未知 entity type：{etype}")
        if surface not in ABBREV_SURFACES | {"full", "eng_mix"}:
            raise ValueError(f"未知 surface：{surface}")
        start = self._pos
        self.raw(s)
        end = self._pos
        if not s:
            raise ValueError("entity 文字不可為空字串")
        self.entities.append(
            {"start": start, "end": end, "type": etype, "entity_group": group, "surface": surface}
        )
        return self

    def build(self) -> dict:
        text = "".join(self._parts)
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "text": text,
            "entities": self.entities,
        }


# ---------------------------------------------------------------------------
# d1：會議紀錄：出席者列表（職稱+全名），內文只用簡稱／姓氏，決議事項
# ---------------------------------------------------------------------------
def build_doc1() -> dict:
    b = DocBuilder("d1", "潤達生醫股份有限公司 112 年度第三季部門主管會議紀錄")

    g_org = b.group()
    g_chen = b.group()
    g_lin = b.group()
    g_wang = b.group()
    g_li = b.group()
    g_huang = b.group()
    g_chang = b.group()
    g_loc1 = b.group()
    g_loc2 = b.group()
    g_loc3 = b.group()

    b.ent("潤達生醫股份有限公司", "ORG", g_org, "full")
    b.raw(" 112 年度第三季部門主管會議紀錄\n\n")
    b.raw("會議日期：112 年 9 月 18 日（週三）下午 2 時\n")
    b.raw("會議地點：")
    b.ent("潤達生醫股份有限公司", "ORG", g_org, "full")
    b.raw(" ")
    b.ent("內湖", "LOCATION", g_loc3, "full")
    b.raw("總部 3 樓會議室\n")
    b.raw("主持人：")
    b.ent("陳建宏", "PERSON", g_chen, "full")
    b.raw(" 總經理\n\n")
    b.raw("出席：\n")
    b.ent("陳建宏", "PERSON", g_chen, "full")
    b.raw(" 總經理\n")
    b.ent("林雅婷", "PERSON", g_lin, "full")
    b.raw(" 財務經理\n")
    b.ent("王志豪", "PERSON", g_wang, "full")
    b.raw(" 業務經理\n")
    b.ent("李佳穎", "PERSON", g_li, "full")
    b.raw(" 研發部經理\n")
    b.ent("Kevin 黃", "PERSON", g_huang, "eng_mix")
    b.raw(" 資訊部主管\n")
    b.raw("記錄：")
    b.ent("張書宇", "PERSON", g_chang, "full")
    b.raw(" 人資專員\n\n")

    b.raw("一、財務概況\n")
    b.ent("林經理", "PERSON", g_lin, "title_surname")
    b.raw("稍後補充第三季財測數字，累計營收較去年同期成長約一成二，毛利率維持穩定。")
    b.ent("陳總", "PERSON", g_chen, "title_surname")
    b.raw("對此表示肯定，並提醒各部門留意年底前的成本控管。\n\n")

    b.raw("二、業務進度\n")
    b.ent("王經理", "PERSON", g_wang, "title_surname")
    b.raw("回報業務進度，第三季新增訂單較預期成長一成，主要來自中部客戶群的追加採購。")
    b.ent("陳總", "PERSON", g_chen, "title_surname")
    b.raw("指示業務團隊持續追蹤大型客戶的續約時程。\n\n")

    b.raw("三、研發時程\n")
    b.ent("佳穎", "PERSON", g_li, "nickname")
    b.raw("補充研發時程可能延後兩週，主因為新產品線的驗證項目增加。")
    b.ent("陳總", "PERSON", g_chen, "title_surname")
    b.raw("請研發部門提出調整後的時程表，於下次會議前提交。\n\n")

    b.raw("四、資訊系統\n")
    b.ent("黃主管", "PERSON", g_huang, "title_surname")
    b.raw("表示新系統上線後將降低人工作業時間，預計十一月完成教育訓練。\n\n")

    b.raw("五、決議事項\n")
    b.raw("1. ")
    b.ent("潤達", "ORG", g_org, "abbrev")
    b.raw("近期於")
    b.ent("新竹科學園區", "LOCATION", g_loc1, "full")
    b.raw("擴建二廠，預計明年第一季投產，由")
    b.ent("陳總", "PERSON", g_chen, "title_surname")
    b.raw("責成")
    b.ent("王經理", "PERSON", g_wang, "title_surname")
    b.raw("協調產線人力配置。\n")
    b.raw("2. 下次部門主管會議訂於")
    b.ent("高雄軟體園區", "LOCATION", g_loc2, "full")
    b.raw("辦公室召開，時間另行通知。\n\n")

    b.raw("會議紀錄整理：")
    b.ent("張書宇", "PERSON", g_chang, "full")
    b.raw("\n")

    return b.build()


# ---------------------------------------------------------------------------
# d2：合約摘要：甲乙方全名反覆出現、後面改用「甲方」「本公司」（不標，非literal識別字串）、
#     統編、地址、負責人身分證
# ---------------------------------------------------------------------------
def build_doc2() -> dict:
    b = DocBuilder("d2", "合作開發服務合約摘要")

    g_org_a = b.group()
    g_org_b = b.group()
    g_person_a = b.group()
    g_person_b = b.group()
    g_loc_a = b.group()
    g_loc_b = b.group()

    ubn_a = make_ubn("1234567")
    ubn_b = make_ubn("2345678")
    id_a = make_tw_id("C", "1", "5678901")
    id_b = make_tw_id("M", "2", "6789012")

    b.raw("合作開發服務合約摘要\n\n")
    b.raw("立約人：\n")
    b.raw("甲方：")
    b.ent("昌隆國際企業股份有限公司", "ORG", g_org_a, "full")
    b.raw("（以下簡稱「甲方」）\n")
    b.raw("統一編號：")
    b.ent(ubn_a, "TW_UBN", g_org_a, "full")
    b.raw("\n")
    b.raw("地址：")
    b.ent("台中市西屯區", "LOCATION", g_loc_a, "full")
    b.raw("文心路三段 99 號 8 樓\n")
    b.raw("代表人：")
    b.ent("陳威廷", "PERSON", g_person_a, "full")
    b.raw("（身分證統一編號：")
    b.ent(id_a, "TW_NATIONAL_ID", g_person_a, "full")
    b.raw("）\n\n")

    b.raw("乙方：")
    b.ent("翊順科技有限公司", "ORG", g_org_b, "full")
    b.raw("（以下簡稱「乙方」）\n")
    b.raw("統一編號：")
    b.ent(ubn_b, "TW_UBN", g_org_b, "full")
    b.raw("\n")
    b.raw("地址：")
    b.ent("新北市板橋區", "LOCATION", g_loc_b, "full")
    b.raw("縣民大道二段 168 號 12 樓\n")
    b.raw("代表人：")
    b.ent("蘇貞怡", "PERSON", g_person_b, "full")
    b.raw("（身分證統一編號：")
    b.ent(id_b, "TW_NATIONAL_ID", g_person_b, "full")
    b.raw("）\n\n")

    b.raw("第一條　合作內容\n")
    b.raw("甲方委託乙方進行客製化系統開發，乙方應依附件規格書完成交付。")
    b.ent("昌隆", "ORG", g_org_a, "abbrev")
    b.raw("近期已完成新一輪增資，本專案為擴大內部系統量能之一環。\n\n")

    b.raw("第二條　價金與付款\n")
    b.raw("本約總價金為新台幣三百八十萬元整，甲方應於簽約後七個工作天內支付訂金三成，")
    b.raw("餘款於驗收合格後三十日內一次付清。若甲方逾期未付款，乙方得暫停後續交付項目。\n\n")

    b.raw("第三條　交付與驗收\n")
    b.raw("乙方應於本約簽訂後四個月內完成系統交付，並提供為期一個月之教育訓練。")
    b.ent("翊順科技有限公司", "ORG", g_org_b, "full")
    b.raw("如未能於期限內完成交付，本公司（甲方）得解除契約並要求返還已付價金。\n\n")

    b.raw("第四條　保密義務\n")
    b.raw("雙方就本約所悉他方之營業秘密、客戶資料及技術文件，均應嚴格保密，")
    b.raw("不得洩漏予無關第三人，此保密義務於本約終止後仍持續有效五年。\n\n")

    b.raw("第五條　爭議處理\n")
    b.raw("因本約所生爭議，雙方同意以")
    b.ent("台中市", "LOCATION", g_loc_a, "abbrev")
    b.raw("地方法院為第一審管轄法院。\n")

    return b.build()


# ---------------------------------------------------------------------------
# d3：報價單：表格式（公司/聯絡人/電話/email/統編逐欄）、備註欄有人名
# ---------------------------------------------------------------------------
def build_doc3() -> dict:
    b = DocBuilder("d3", "報價單 QT-2026-0417")

    g_org_v = b.group()
    g_org_c = b.group()
    g_person_v = b.group()
    g_person_c = b.group()
    g_person_eng = b.group()

    ubn_v = make_ubn("3456789")
    ubn_c = make_ubn("4567890")

    b.raw("報價單\n\n")
    b.raw("報價單號：QT-2026-0417\n")
    b.raw("報價日期：2026 年 7 月 10 日\n")
    b.raw("有效期限：2026 年 8 月 9 日\n\n")

    b.raw("廠商資料\n")
    b.raw("公司名稱 | ")
    b.ent("卓亞科技股份有限公司", "ORG", g_org_v, "full")
    b.raw("\n")
    b.raw("聯絡人 | ")
    b.ent("何家榮", "PERSON", g_person_v, "full")
    b.raw("\n")
    b.raw("職稱 | 業務副理\n")
    b.raw("電話 | ")
    b.ent("04-2359-8877", "LANDLINE_TW", g_org_v, "full")
    b.raw("\n")
    b.raw("手機 | ")
    b.ent("0933-215-608", "MOBILE_TW", g_person_v, "full")
    b.raw("\n")
    b.raw("Email | ")
    b.ent("jiarong.ho@zhuoya-tech.com.tw", "EMAIL", g_person_v, "full")
    b.raw("\n")
    b.raw("統一編號 | ")
    b.ent(ubn_v, "TW_UBN", g_org_v, "full")
    b.raw("\n\n")

    b.raw("客戶資料\n")
    b.raw("公司名稱 | ")
    b.ent("恆星國際顧問有限公司", "ORG", g_org_c, "full")
    b.raw("\n")
    b.raw("聯絡人 | ")
    b.ent("白書瑋", "PERSON", g_person_c, "full")
    b.raw("\n")
    b.raw("電話 | ")
    b.ent("(02) 8771-2266", "LANDLINE_TW", g_org_c, "full")
    b.raw("\n")
    b.raw("Email | ")
    b.ent("swbai@hengxing-consult.tw", "EMAIL", g_person_c, "full")
    b.raw("\n")
    b.raw("統一編號 | ")
    b.ent(ubn_c, "TW_UBN", g_org_c, "full")
    b.raw("\n\n")

    b.raw("品項明細\n")
    b.raw("項次 | 品名規格 | 數量 | 單價 | 小計\n")
    b.raw("1 | 企業版授權（年約） | 20 | 12,000 | 240,000\n")
    b.raw("2 | 導入教育訓練（3 日） | 1 | 60,000 | 60,000\n")
    b.raw("3 | 客製化報表開發 | 1 | 85,000 | 85,000\n\n")

    b.raw("合計金額：新台幣 385,000 元整（未稅）\n\n")

    b.raw("備註：本報價需經")
    b.ent("恆星國際顧問有限公司", "ORG", g_org_c, "full")
    b.raw("內部採購簽核，原則以")
    b.ent("白書瑋", "PERSON", g_person_c, "full")
    b.raw("回簽為準；技術問題請洽")
    b.ent("卓亞科技", "ORG", g_org_v, "abbrev")
    b.ent("何副理", "PERSON", g_person_v, "title_surname")
    b.raw("，或直接聯繫工程窗口")
    b.ent("Kevin 黃", "PERSON", g_person_eng, "eng_mix")
    b.raw("（分機 208）。\n")

    return b.build()


# ---------------------------------------------------------------------------
# d4：email 往來串：署名檔、副本收件人、引用前一封署名、英文名+中文姓
# ---------------------------------------------------------------------------
def build_doc4() -> dict:
    b = DocBuilder("d4", "Email 往來：11 月訂單交期確認")

    g_david = b.group()
    g_amy = b.group()
    g_su = b.group()
    g_wang = b.group()
    g_org_cai = b.group()
    g_org_yishun = b.group()

    b.raw("寄件者：")
    b.ent("David 張", "PERSON", g_david, "eng_mix")
    b.raw(" <")
    b.ent("david.chang@cairisk-trading.com", "EMAIL", g_david, "full")
    b.raw(">\n")
    b.raw("收件者：")
    b.ent("蘇貞怡", "PERSON", g_su, "full")
    b.raw(" <")
    b.ent("alice.su@yishun-tech.com.tw", "EMAIL", g_su, "full")
    b.raw(">\n")
    b.raw("副本：")
    b.ent("Amy Lin", "PERSON", g_amy, "eng_mix")
    b.raw(" <")
    b.ent("amy.lin@yishun-tech.com.tw", "EMAIL", g_amy, "full")
    b.raw(">；財務部 ")
    b.ent("王婉如", "PERSON", g_wang, "full")
    b.raw(" <")
    b.ent("wanru.wang@yishun-tech.com.tw", "EMAIL", g_wang, "full")
    b.raw(">\n")
    b.raw("主旨：Re: 11 月訂單交期確認\n")
    b.raw("時間：2026 年 7 月 24 日 上午 10:32\n\n")

    b.ent("蘇貞怡", "PERSON", g_su, "full")
    b.raw("小姐 您好，\n\n")
    b.raw("關於上一封提到的交期問題，我方已與供應商確認，可於 8 月 5 日前完成備料。")
    b.raw("麻煩請 ")
    b.ent("Amy", "PERSON", g_amy, "eng_given")
    b.raw(" 協助確認貴司倉儲窗口是否能配合驗收時間，若有調整請儘速回覆，以免影響出貨排程。\n\n")
    b.raw("另外財務部")
    b.ent("王小姐", "PERSON", g_wang, "honorific")
    b.raw("提到的匯款帳戶資訊，我這邊已請主管更新，近日會另行提供。\n\n")

    b.raw("Best regards,\n")
    b.ent("David 張", "PERSON", g_david, "eng_mix")
    b.raw("\n")
    b.ent("采風國際貿易有限公司", "ORG", g_org_cai, "full")
    b.raw(" 業務經理\n")
    b.raw("Tel: ")
    b.ent("02-2758-3391", "LANDLINE_TW", g_org_cai, "full")
    b.raw(" / Mobile: ")
    b.ent("0912-668-204", "MOBILE_TW", g_david, "full")
    b.raw("\n\n")

    b.raw("------------------------------------------------\n")
    b.raw("寄件者：")
    b.ent("蘇貞怡", "PERSON", g_su, "full")
    b.raw("\n")
    b.raw("收件者：")
    b.ent("David", "PERSON", g_david, "eng_given")
    b.raw("\n")
    b.raw("時間：2026 年 7 月 23 日 下午 4:15\n")
    b.raw("主旨：11 月訂單交期確認\n\n")

    b.ent("David", "PERSON", g_david, "eng_given")
    b.raw(" 您好，\n\n")
    b.raw("上週提到的訂單交期，想跟您確認是否能配合我方原訂的到貨時間，如有困難請提前告知，")
    b.raw("我們會請 ")
    b.ent("Amy", "PERSON", g_amy, "eng_given")
    b.raw(" 那邊調整倉儲排程。謝謝！\n\n")

    b.ent("蘇貞怡", "PERSON", g_su, "full")
    b.raw("\n")
    b.ent("翊順科技有限公司", "ORG", g_org_yishun, "full")
    b.raw(" 採購專員\n")
    b.ent("alice.su@yishun-tech.com.tw", "EMAIL", g_su, "full")
    b.raw("\n")
    b.ent("(02) 2758-9012", "LANDLINE_TW", g_org_yishun, "full")
    b.raw("\n")
    b.raw("------------------------------------------------\n")

    return b.build()


# ---------------------------------------------------------------------------
# d5：內部備忘錄：暱稱（小陳、老王）、部門名、專案代號、間接指稱
# ---------------------------------------------------------------------------
def build_doc5() -> dict:
    b = DocBuilder("d5", "內部備忘錄：曙光專案倉儲改造期程調整通知")

    g_org = b.group()
    g_wang = b.group()
    g_chen = b.group()
    g_lin = b.group()
    g_wei = b.group()
    g_org_hecheng = b.group()
    g_loc = b.group()

    b.raw("內部備忘錄\n\n")
    b.raw("發文單位：企劃部\n")
    b.raw("發文日期：2026 年 7 月 20 日\n")
    b.raw("主旨：「曙光專案」倉儲改造期程調整通知\n\n")

    b.raw("各位同仁好，\n\n")
    b.raw("「曙光專案」（倉儲自動化升級）因設備廠商延遲交貨，原訂 9 月完工日期需延後至 10 月中旬。")
    b.raw("詳細影響評估如下：\n\n")

    b.raw("一、進度調整\n")
    b.raw("負責統籌的")
    b.ent("老王", "PERSON", g_wang, "nickname")
    b.raw("（倉儲部經理")
    b.ent("王明德", "PERSON", g_wang, "full")
    b.raw("）已與設備商重新確認交期，預計 9 月底可完成第一階段安裝。")
    b.ent("小陳", "PERSON", g_chen, "nickname")
    b.raw("（業務部")
    b.ent("陳柏勳", "PERSON", g_chen, "full")
    b.raw("）提醒，受影響最大的是台中物流中心的客戶，尤其是")
    b.ent("老王", "PERSON", g_wang, "nickname")
    b.raw("之前提過的那家南部經銷商（即上月來訪的")
    b.ent("合誠貿易", "ORG", g_org_hecheng, "abbrev")
    b.raw("那位客戶），需要提前告知延誤可能性。\n\n")

    b.raw("二、人力調度\n")
    b.raw("企劃部")
    b.ent("林淑芬", "PERSON", g_lin, "full")
    b.raw("將協助彙整各站點回報資料，如有問題請洽")
    b.ent("淑芬", "PERSON", g_lin, "nickname")
    b.raw("分機 115。\n\n")

    b.raw("三、客戶溝通\n")
    b.raw("業務部")
    b.ent("陳柏勳", "PERSON", g_chen, "full")
    b.raw("的客戶名單中，以")
    b.ent("偉成", "PERSON", g_wei, "nickname")
    b.raw("的客戶最需優先聯繫，因為對方原訂十月要辦促銷活動。麻煩")
    b.ent("小陳", "PERSON", g_chen, "nickname")
    b.raw("這週內完成回覆。\n\n")

    b.raw("四、其他\n")
    b.raw("下週三企劃部與倉儲部將召開跨部門會議，地點訂在")
    b.ent("星橋物流股份有限公司", "ORG", g_org, "full")
    b.raw("總部（")
    b.ent("台中市南屯區", "LOCATION", g_loc, "full")
    b.raw("）二樓會議室，屆時請")
    b.ent("老王", "PERSON", g_wang, "nickname")
    b.raw("與")
    b.ent("小陳", "PERSON", g_chen, "nickname")
    b.raw("一併出席報告最新進度。\n\n")

    b.raw("企劃部 敬啟\n")

    return b.build()


# ---------------------------------------------------------------------------
# d6：財報摘要：多家公司名並列、中英混排、金額
# ---------------------------------------------------------------------------
def build_doc6() -> dict:
    b = DocBuilder("d6", "2026 年第二季集團子公司營運摘要")

    g_shenghui = b.group()
    g_mulan = b.group()
    g_meridian = b.group()
    g_cai = b.group()
    g_loc = b.group()
    g_loc_jhunan = b.group()

    b.raw("2026 年第二季集團子公司營運摘要\n\n")

    b.raw("一、")
    b.ent("陞暉精密工業股份有限公司", "ORG", g_shenghui, "full")
    b.raw("（國內主力生產基地）\n")
    b.raw("本季合併營收新台幣 12.6 億元，較去年同期成長 8.3%；毛利率 28.5%，較上季提升 1.2 個百分點。")
    b.raw("主要成長動能來自車用電子零組件出貨增加。")
    b.ent("陞暉", "ORG", g_shenghui, "abbrev")
    b.raw("本季資本支出約新台幣 3.2 億元，用於")
    b.ent("竹南", "LOCATION", g_loc_jhunan, "full")
    b.raw("廠自動化產線擴建。\n\n")

    b.raw("二、")
    b.ent("沐蘭 Global 台灣分公司", "ORG", g_mulan, "full")
    b.raw("（通路暨售後服務）\n")
    b.raw("本季營收新台幣 4.1 億元，較去年同期成長 15%。")
    b.ent("沐蘭 Global", "ORG", g_mulan, "abbrev")
    b.raw("已完成南部服務據點整併，由原本 3 處合併為")
    b.ent("高雄", "LOCATION", g_loc, "full")
    b.raw("單一據點，預期第三季起可降低營運費用約新台幣 800 萬元。\n\n")

    b.raw("三、")
    b.ent("Meridian TechCorp 台灣分公司", "ORG", g_meridian, "full")
    b.raw("（策略合作夥伴通路）\n")
    b.raw("本季受匯率波動影響，美元計價營收換算後較上季下滑 4%，約為新台幣 2.3 億元。")
    b.ent("Meridian TechCorp", "ORG", g_meridian, "abbrev")
    b.raw("管理層表示已與")
    b.ent("陞暉精密工業", "ORG", g_shenghui, "abbrev")
    b.raw("洽談擴大代理範圍，預計第三季簽署新約。\n\n")

    b.raw("四、綜合評估\n")
    b.raw("集團三大子公司（")
    b.ent("陞暉", "ORG", g_shenghui, "abbrev")
    b.raw("、")
    b.ent("沐蘭 Global", "ORG", g_mulan, "abbrev")
    b.raw("、")
    b.ent("Meridian TechCorp", "ORG", g_meridian, "abbrev")
    b.raw("）合計本季營收約新台幣 19 億元，較去年同期成長約 9.6%。集團財務長")
    b.ent("蔡文雄", "PERSON", g_cai, "full")
    b.raw("提醒，")
    b.ent("沐蘭", "ORG", g_mulan, "abbrev")
    b.raw("近期人事異動頻繁，需留意交接風險；")
    b.ent("陞暉", "ORG", g_shenghui, "abbrev")
    b.raw("則因擴產計畫，下季資本支出可能再增加新台幣 1.5 億元。\n")

    return b.build()


# ---------------------------------------------------------------------------
# d7：客訴處理紀錄：客戶姓名、手機、地址、訂單編號、處理人員
# ---------------------------------------------------------------------------
def build_doc7() -> dict:
    b = DocBuilder("d7", "客訴處理紀錄 CS-2026-3312")

    g_cai = b.group()
    g_you = b.group()
    g_huang = b.group()
    g_loc = b.group()
    g_org = b.group()

    b.raw("客訴處理紀錄\n\n")
    b.raw("案件編號：CS-2026-3312\n")
    b.raw("受理日期：2026 年 7 月 15 日\n")
    b.raw("處理人員：客服部 ")
    b.ent("蔡佳玲", "PERSON", g_cai, "full")
    b.raw("\n\n")

    b.raw("客戶資訊\n")
    b.raw("客戶姓名：")
    b.ent("游明哲", "PERSON", g_you, "full")
    b.raw("\n")
    b.raw("聯絡電話：")
    b.ent("0921-556-873", "MOBILE_TW", g_you, "full")
    b.raw("\n")
    b.raw("收件地址：")
    b.ent("台南市永康區", "LOCATION", g_loc, "full")
    b.raw("（其餘地址略）\n")
    b.raw("訂單編號：ORD-20260628-0447\n\n")

    b.raw("申訴內容\n")
    b.ent("游先生", "PERSON", g_you, "honorific")
    b.raw("來電表示，訂單 ORD-20260628-0447 於 7 月 10 日收到的商品有部分零件短少，")
    b.raw("要求盡快補寄或退款。經查此訂單原由業務部")
    b.ent("黃柏睿", "PERSON", g_huang, "full")
    b.raw("協助處理，")
    b.ent("黃柏睿", "PERSON", g_huang, "full")
    b.raw("確認出貨明細後，發現包裝流程確有疏漏。\n\n")

    b.raw("處理結果\n")
    b.raw("客服部")
    b.ent("蔡佳玲", "PERSON", g_cai, "full")
    b.raw("於 7 月 16 日聯繫")
    b.ent("游先生", "PERSON", g_you, "honorific")
    b.raw("，確認補寄短少零件，預計 7 月 20 日前送達；另提供訂單金額 5% 折價券作為補償。")
    b.ent("游先生", "PERSON", g_you, "honorific")
    b.raw("表示可接受此處理方式。\n\n")

    b.raw("後續追蹤\n")
    b.raw("本案由")
    b.ent("蔡佳玲", "PERSON", g_cai, "full")
    b.raw("列管，若 7 月 20 日前商品未送達，將由")
    b.ent("黃柏睿", "PERSON", g_huang, "full")
    b.raw("協同物流廠商")
    b.ent("星橋物流股份有限公司", "ORG", g_org, "full")
    b.raw("（即本次配送商）進行加急處理。案件預計 7 月 22 日結案。\n")

    return b.build()


BUILDERS = [
    build_doc1,
    build_doc2,
    build_doc3,
    build_doc4,
    build_doc5,
    build_doc6,
    build_doc7,
]


def self_check(records: list[dict]) -> list[str]:
    """回傳錯誤清單（空 list = 全過）。"""
    errors: list[str] = []
    seen_ids: set[str] = set()

    for rec in records:
        doc_id = rec["doc_id"]
        text = rec["text"]

        if doc_id in seen_ids:
            errors.append(f"{doc_id}: 重複的 doc_id")
        seen_ids.add(doc_id)

        if not (MIN_DOC_LEN <= len(text) <= MAX_DOC_LEN):
            errors.append(f"{doc_id}: 文件長度 {len(text)} 不在 {MIN_DOC_LEN}-{MAX_DOC_LEN} 範圍內")

        spans = []
        for i, ent in enumerate(rec["entities"]):
            start, end, etype = ent["start"], ent["end"], ent["type"]
            if not (0 <= start < end <= len(text)):
                errors.append(f"{doc_id}: entity[{i}] offsets 不合法 ({start},{end})")
                continue
            surface_text = text[start:end]
            if not surface_text.strip():
                errors.append(f"{doc_id}: entity[{i}] span 是空白")
            if etype not in VALID_TYPES:
                errors.append(f"{doc_id}: entity[{i}] type 不合法 {etype!r}")
            if etype == "TW_UBN" and not validate_ubn(surface_text):
                errors.append(f"{doc_id}: entity[{i}] 統編 checksum 不過：{surface_text!r}")
            if etype == "TW_NATIONAL_ID" and not validate_tw_id(surface_text):
                errors.append(f"{doc_id}: entity[{i}] 身分證 checksum 不過：{surface_text!r}")
            spans.append((start, end, i))

        spans.sort()
        for (_s1, e1, i1), (s2, _e2, i2) in zip(spans, spans[1:], strict=False):
            if s2 < e1:
                errors.append(f"{doc_id}: entity[{i1}] 與 entity[{i2}] 重疊")

    total_entities = sum(len(r["entities"]) for r in records)
    abbrev_entities = sum(
        1 for r in records for e in r["entities"] if e["surface"] in ABBREV_SURFACES
    )
    ratio = abbrev_entities / total_entities if total_entities else 0.0
    if ratio < MIN_ABBREV_RATIO:
        errors.append(
            f"簡稱/暱稱比例 {ratio:.1%} 低於要求下限 {MIN_ABBREV_RATIO:.0%}"
            f"（{abbrev_entities}/{total_entities}）"
        )

    if not (5 <= len(records) <= 8):
        errors.append(f"文件份數 {len(records)} 不在 5-8 份範圍內")

    return errors


def main() -> int:
    records = [builder() for builder in BUILDERS]
    errors = self_check(records)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    total_entities = sum(len(r["entities"]) for r in records)
    abbrev_entities = sum(
        1 for r in records for e in r["entities"] if e["surface"] in ABBREV_SURFACES
    )
    print(f"寫入 {OUT.relative_to(ROOT)}：{len(records)} 份文件、{total_entities} 個實體標註")
    print(f"簡稱/暱稱類 surface：{abbrev_entities}/{total_entities} = "
          f"{abbrev_entities / total_entities:.1%}")
    for rec in records:
        print(f"  {rec['doc_id']}：{len(rec['text'])} 字、{len(rec['entities'])} 實體")

    if errors:
        print(f"\nFAIL：{len(errors)} 個錯誤")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("\nPASS：全部自我檢查通過")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

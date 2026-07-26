"""名稱正規化與自動變體。"""

from __future__ import annotations

import re
import unicodedata

from safepaste.pipeline.models import EntityType

_LATIN_RE = re.compile(r"[A-Za-z]")
_ALL_CJK_RE = re.compile(r"[一-鿿]+")

# 複姓（取前 2 字）；其餘常見單姓（取前 1 字）。涵蓋台灣前 100 常見姓氏。
DOUBLE_SURNAMES = ("歐陽", "司馬", "上官", "諸葛", "司徒", "夏侯", "皇甫")

SINGLE_SURNAMES = frozenset(
    "陳林黃張李王吳劉蔡楊"
    "許鄭謝郭洪邱曾廖賴徐"
    "周葉蘇莊呂江何蕭羅高"
    "潘簡朱鍾彭游詹胡施沈"
    "余趙盧梁顏柯阮陸孫馬"
    "董溫卓藍馮紀蔣湯田姚"
    "韓童涂康冷龔崔鄒岳巫"
    "白石姜范金邵錢龍尤戴"
    "傅唐段雷侯宋秦尹汪韋"
    "曹袁薛熊程丁方孔毛牛"
)

# PERSON 守門 2：canonical 不得以這些職稱字詞結尾（否則 GLiNER 把「職稱+姓」直接
# 偵測成一個 PERSON 時，再拆姓名會產生「主管」這類職稱殘留當候選，到處誤配）。
TITLES = (
    "經理", "副理", "協理", "總經理", "執行長", "董事長", "總監", "主任",
    "課長", "組長", "專員", "工程師", "顧問", "律師", "會計師", "醫師",
    "老師", "教授", "先生", "小姐", "女士", "主管", "襄理", "副總",
    "總", "董", "長",
)

# ORG：法律後綴（去尾綴第一層）與業別尾綴（去尾綴第二層），逐層鏈式剝除，
# 每一層中間結果都是候選。
LEGAL_SUFFIXES = (
    "股份有限公司", "有限公司", "股份公司", "企業社", "商行",
    "工作室", "事務所", "基金會", "協會", "合作社",
)

SECTOR_SUFFIXES = (
    "營造", "科技", "資訊", "國際", "貿易", "實業", "企業", "精密",
    "工業", "電子", "生技", "投資", "開發", "建設", "顧問", "設計",
    "傳媒", "物流", "製藥", "材料",
)


def normalize(s: str) -> str:
    """比對用正規化：NFKC、strip、latin casefold（CJK 不受影響）。"""
    return unicodedata.normalize("NFKC", s).strip().casefold()


def canonical_form(s: str) -> str:
    """儲存用正規化：NFKC + strip，保留大小寫。"""
    return unicodedata.normalize("NFKC", s).strip()


def auto_variants(canonical: str) -> list[str]:
    """自動變體：latin 全大寫 / 全小寫；中文不自動產生簡稱（v1 由人工加）。"""
    if not _LATIN_RE.search(canonical):
        return []
    out: list[str] = []
    for variant in (canonical.upper(), canonical.lower()):
        if variant != canonical and variant not in out:
            out.append(variant)
    return out


def _person_surname(canonical: str) -> str | None:
    """取姓氏：複姓優先（需 canonical 比複姓長），否則單姓；不在已知姓氏集合回 None。"""
    for compound in DOUBLE_SURNAMES:
        if canonical.startswith(compound) and len(canonical) > len(compound):
            return compound
    if canonical[0] in SINGLE_SURNAMES:
        return canonical[0]
    return None


def _person_candidates(canonical: str) -> list[str]:
    """PERSON 候選：latin 走空白拆分；純中文需先過三道守門（長度/職稱結尾/姓氏）。"""
    if _LATIN_RE.search(canonical):
        return [token for token in canonical.split() if len(token) >= 2]

    # 守門 1：長度 2-4 且全為中日韓統一表意文字
    if not (2 <= len(canonical) <= 4) or not _ALL_CJK_RE.fullmatch(canonical):
        return []
    # 守門 2：不得以已知職稱字詞結尾（擋下「黃主管」這類職稱+姓被直接偵測成
    # PERSON 的情況，避免拆出「主管」這種職稱殘留當候選）
    if any(canonical.endswith(title) for title in TITLES):
        return []
    # 守門 3：姓氏必須在已知姓氏集合內
    surname = _person_surname(canonical)
    if surname is None:
        return []

    given = canonical[len(surname) :]
    out: list[str] = [surname + title for title in TITLES]
    # 守門 4：去掉姓氏後若以職稱開頭，剩下的就不是名字，不能當暱稱候選。
    # 守門 2 只看結尾，接不住職稱夾在中間的偵測誤差：文件寫「由陳總責成王經理協調」，
    # GLiNER 多吃一個字把「陳總責」判成 PERSON，拆姓後得到「總責」這種碎片。
    if len(given) >= 2 and not any(given.startswith(title) for title in TITLES):
        out.append(given)
    out.append("小" + surname)
    out.append("老" + surname)
    return out


def _peel_suffix_chain(current: str, suffixes: tuple[str, ...]) -> list[str]:
    """依序剝除最長匹配的尾綴，每剝一層就把剩下的部分記為一個候選。"""
    ordered = sorted(suffixes, key=len, reverse=True)
    produced: list[str] = []
    while True:
        matched = next(
            (suf for suf in ordered if len(current) > len(suf) and current.endswith(suf)),
            None,
        )
        if matched is None:
            return produced
        current = current[: -len(matched)]
        produced.append(current)


def _org_candidates(canonical: str) -> list[str]:
    """ORG 候選：先剝法律後綴鏈，再對剩餘部分剝業別尾綴鏈；每層中間結果都留。"""
    legal_produced = _peel_suffix_chain(canonical, LEGAL_SUFFIXES)
    current = legal_produced[-1] if legal_produced else canonical
    sector_produced = _peel_suffix_chain(current, SECTOR_SUFFIXES)
    return legal_produced + sector_produced


def name_variant_candidates(canonical: str, etype: EntityType) -> list[str]:
    """對 canonical 產生變體候選（純函數，不碰文件內容，不做長度/存在性/碰撞過濾，
    過濾一律在 mapping/expand.py 做）。"""
    if etype == EntityType.PERSON:
        return _person_candidates(canonical)
    if etype == EntityType.ORG:
        return _org_candidates(canonical)
    return []

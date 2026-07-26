"""多個 NER 引擎聯集：把不同模型的偵測結果合併，用覆蓋率換一點誤報。

為什麼要聯集，而不是二選一（benchmarks/results.md，120 句 143 實體，寬鬆 recall）：

    類型        GLiNER    CKIP     聯集
    人名        0.962     0.923    1.000
    公司名      0.757     0.811    0.824
    地名        1.000     0.824    1.000
    漏抓總數    20        21       13

兩個模型各有強項，而且弱點不同類。如果讓使用者「二選一」，接受 GPL-3.0 換到 CKIP
的人，公司名 recall 從 0.757 升到 0.811，但地名 recall 從 1.000 掉到 0.824 — 一個
標榜「加強」的選項卻讓某一類變差，這對遮蔽工具是缺陷不是取捨。聯集則是每一類都追
平或超越單跑，漏抓少三成五。

代價誠實列出：誤報從 31 升到 38（120 句多 7 個），每句從 312 ms 升到 450 ms。

會接受這個代價，是因為遮蔽任務的失誤不對稱：漏抓（recall 不足）會外洩真實資料，多
抓（precision 不足）只是多蓋幾個字，而且第四道防線的人工複核可以把多抓的取消掉。

合併規則直接沿用 detect.base.resolve_overlaps：重疊時較長的 span 勝出，也就是「蓋得
比較多的那個贏」，同樣是往安全的方向倒。
"""

from __future__ import annotations

import logging

from safepaste.detect.base import resolve_overlaps
from safepaste.detect.ner.base import NerEngine, ProgressCallback
from safepaste.pipeline.models import Detection

log = logging.getLogger(__name__)

# 授權嚴格程度排序：合成引擎對外宣告的授權，取成員中最嚴格的那個
_LICENSE_RANK = {"MIT": 0, "Apache-2.0": 1, "GPL-3.0": 2}


class CompositeNerEngine:
    """同時跑多個 NER 引擎並取聯集。任一引擎可用即可用。"""

    engine_id = "composite"

    def __init__(self, engines: list[NerEngine]) -> None:
        if not engines:
            raise ValueError("CompositeNerEngine 至少需要一個引擎")
        self.engines = engines

    @property
    def display_name(self) -> str:
        return " + ".join(e.display_name for e in self.engines) + "（聯集）"

    @property
    def license(self) -> str:
        """對外宣告最嚴格的成員授權：使用者看到的必須是實際受哪個條款拘束。"""
        return max((e.license for e in self.engines), key=lambda lic: _LICENSE_RANK.get(lic, 99))

    @property
    def download_size_mb(self) -> int:
        return sum(e.download_size_mb for e in self.engines)

    def is_available(self) -> bool:
        return any(e.is_available() for e in self.engines)

    def ensure_installed(self, progress_cb: ProgressCallback | None = None) -> None:
        total = len(self.engines)
        for idx, engine in enumerate(self.engines):
            def scaled(frac: float, msg: str, _i: int = idx) -> None:
                if progress_cb:
                    progress_cb((_i + frac) / total, msg)

            engine.ensure_installed(scaled)

    def predict(self, block_id: str, text: str) -> list[Detection]:
        """跑所有可用引擎並合併。

        單一引擎爆掉不能讓整份文件變成零偵測（那是無聲降級成「什麼都沒遮」），所以
        逐一容錯；但如果**全部**都失敗，就把第一個錯誤丟出去，不假裝這份文件很乾淨。
        """
        merged: list[Detection] = []
        first_error: Exception | None = None
        ran = 0

        for engine in self.engines:
            if not engine.is_available():
                continue
            try:
                merged.extend(engine.predict(block_id, text))
                ran += 1
            except Exception as exc:  # noqa: BLE001 - 引擎各自的失敗型別不可窮舉
                log.warning("NER 引擎 %s 偵測失敗，改用其餘引擎：%s", engine.engine_id, exc)
                if first_error is None:
                    first_error = exc

        if ran == 0 and first_error is not None:
            raise first_error
        return resolve_overlaps(merged)

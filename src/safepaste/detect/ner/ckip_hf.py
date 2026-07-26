"""CKIP BERT 中文 NER（中研院，GPL-3.0）選配增強引擎。

授權隔離（重要）：`ckiplab/bert-base-chinese-ner` 模型權重是 GPL-3.0，本檔
**絕不 import `ckip_transformers` 套件**（那是 GPL 套件，import 會讓授權傳染到
本案 MIT 主體）。改用 `transformers.AutoModelForTokenClassification` +
`BertTokenizerFast` 直接載入權重，自寫 BIOES→span 的 decode 邏輯。

`transformers` / `torch` 放在 `pyproject.toml` 的
`[project.optional-dependencies].ckip`（`uv sync --extra ckip` 安裝），一律
lazy import：沒裝的環境呼叫 `is_available()` 只會回 False，不會讓主程式
import 失敗。

標籤集是 OntoNotes 18 類 BIOES（`config.json` 的 `id2label`），本引擎只保留
三類給假名化管線用：PERSON → EntityType.PERSON、ORG → EntityType.ORG、
GPE / LOC / FAC → EntityType.LOCATION；其餘（DATE / MONEY / CARDINAL 等）
直接丟棄，不進 Detection 清單。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from safepaste.config import get_config
from safepaste.constants import CKIP_MODEL_ID
from safepaste.detect.chunking import chunk_text, merge_chunk_detections
from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span

if TYPE_CHECKING:  # pragma: no cover - 型別用，避免 import 期載入 torch/transformers
    from transformers import BertTokenizerFast, PreTrainedModel

ProgressCallback = Callable[[float, str], None]

MODEL_DIR_NAME = "ckip-bert-base-chinese-ner"
HF_RESOLVE_BASE = f"https://huggingface.co/{CKIP_MODEL_ID}/resolve/main"

#: 模型目錄要齊全的檔案。上游只提供 `pytorch_model.bin`（無 safetensors），
#: 這也是為什麼不能用 GLiNER 那種純 onnxruntime 路線。
REQUIRED_FILES: tuple[str, ...] = (
    "config.json",
    "pytorch_model.bin",
    "special_tokens_map.json",
    "tokenizer_config.json",
    "vocab.txt",
)

#: pytorch_model.bin 實測 407,021,303 bytes（約 388 MiB），配置檔加總 <1 MB。
DOWNLOAD_SIZE_MB = 390

_DOWNLOAD_TIMEOUT = httpx.Timeout(30.0, read=300.0)
_CHUNK_BYTES = 1 << 20

#: BERT `max_position_embeddings` = 512（含 [CLS]/[SEP]）。中文字元絕大多數
#: 1 字對 1 token，但仍抓保守門檻，避免極少數會被拆成多個 wordpiece 的字元
#: （罕見字、標點變體）把 512 撐爆。
MAX_SEQ_LEN = 512
CHUNK_MAX_CHARS = 450
CHUNK_OVERLAP_CHARS = 50

#: OntoNotes 18 類 → 本案三類的對照；其餘（DATE/MONEY/CARDINAL/...）不在表內，直接丟棄。
_LABEL_TO_ENTITY: dict[str, EntityType] = {
    "PERSON": EntityType.PERSON,
    "ORG": EntityType.ORG,
    "GPE": EntityType.LOCATION,
    "LOC": EntityType.LOCATION,
    "FAC": EntityType.LOCATION,
}


def _model_dir() -> Path:
    """模型目錄（不保證存在）。"""
    return get_config().models_dir / MODEL_DIR_NAME


def _missing_files() -> list[str]:
    """回傳尚缺的檔案相對路徑（空 list = 齊全）。"""
    base = _model_dir()
    return [rel for rel in REQUIRED_FILES if not (base / rel).is_file()]


def _transformers_importable() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        return False
    return True


def _download_one(
    client: httpx.Client, rel: str, dest: Path, on_bytes: Callable[[int, int], None]
) -> None:
    """串流下載單一檔案；先寫 .part 再改名，避免半截檔被當成完成（照 assets.py 的做法）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    url = f"{HF_RESOLVE_BASE}/{rel}"
    with client.stream("GET", url) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        done = 0
        with tmp.open("wb") as fh:
            for chunk in response.iter_bytes(_CHUNK_BYTES):
                fh.write(chunk)
                done += len(chunk)
                on_bytes(done, total)
    tmp.replace(dest)


def _decode_label(label: str) -> tuple[str, str]:
    """`B-PERSON` → `("B", "PERSON")`；`O` → `("O", "")`。"""
    if label == "O" or "-" not in label:
        return "O", ""
    prefix, _, etype = label.partition("-")
    return prefix, etype


class CkipHfEngine:
    """CKIP BERT 中文 NER（中研院）：GPL-3.0，只能當選配增強，NEVER 設為預設。"""

    engine_id = "ckip"
    display_name = "CKIP BERT 中文 NER（中研院）"
    license = "GPL-3.0"
    download_size_mb = DOWNLOAD_SIZE_MB

    def __init__(self) -> None:
        self._model: PreTrainedModel | None = None
        self._tokenizer: BertTokenizerFast | None = None
        self._id2label: dict[int, str] = {}
        self._lock = threading.Lock()

    # ---- NerEngine protocol -------------------------------------------------

    def is_available(self) -> bool:
        """transformers/torch 可 import 且權重已在本機目錄齊全。"""
        if not _transformers_importable():
            return False
        return not _missing_files()

    def ensure_installed(self, progress_cb: ProgressCallback | None = None) -> None:
        base = _model_dir()
        missing = _missing_files()
        if not missing:
            if progress_cb is not None:
                progress_cb(1.0, "CKIP 模型已就緒")
            return
        base.mkdir(parents=True, exist_ok=True)
        total_files = len(missing)
        with httpx.Client(timeout=_DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
            for index, rel in enumerate(missing):

                def on_bytes(done: int, total: int, index: int = index, rel: str = rel) -> None:
                    if progress_cb is None:
                        return
                    inner = (done / total) if total else 0.0
                    fraction = (index + min(inner, 1.0)) / total_files
                    mb = done / (1 << 20)
                    progress_cb(min(fraction, 1.0), f"下載 {rel}（{mb:.1f} MB）")

                _download_one(client, rel, base / rel, on_bytes)
        if progress_cb is not None:
            progress_cb(1.0, "CKIP 模型下載完成")

    def predict(self, block_id: str, text: str) -> list[Detection]:
        """對 `text` 做 NER；超過 `CHUNK_MAX_CHARS` 會先切塊再把偏移合併回全文座標。"""
        if not text.strip():
            return []
        if len(text) <= CHUNK_MAX_CHARS:
            return self._predict_one(block_id, text)
        chunks = chunk_text(text, CHUNK_MAX_CHARS, CHUNK_OVERLAP_CHARS)
        return merge_chunk_detections(
            [(offset, self._predict_one(block_id, chunk)) for offset, chunk in chunks]
        )

    # ---- 內部 ---------------------------------------------------------------

    def _ensure_model(self) -> tuple[PreTrainedModel, BertTokenizerFast, dict[int, str]]:
        """lazy 載入並快取 model / tokenizer（首次載入需讀 ~388 MB 權重，之後重用）。"""
        with self._lock:
            if self._model is None or self._tokenizer is None:
                from transformers import AutoModelForTokenClassification, BertTokenizerFast

                base = _model_dir()
                missing = _missing_files()
                if missing:
                    raise FileNotFoundError(
                        f"CKIP 模型不完整：{base}。請先呼叫 ensure_installed()。"
                        f"缺：{', '.join(missing)}"
                    )
                tokenizer = BertTokenizerFast.from_pretrained(str(base))
                model = AutoModelForTokenClassification.from_pretrained(
                    str(base), use_safetensors=False
                )
                model.eval()
                model.to("cpu")
                self._tokenizer = tokenizer
                self._model = model
                self._id2label = {int(k): v for k, v in model.config.id2label.items()}
            return self._model, self._tokenizer, self._id2label

    def _predict_one(self, block_id: str, text: str) -> list[Detection]:
        import torch

        model, tokenizer, id2label = self._ensure_model()
        encoding = tokenizer(
            text,
            return_offsets_mapping=True,
            return_tensors="pt",
            truncation=True,
            max_length=MAX_SEQ_LEN,
        )
        offsets = encoding.pop("offset_mapping")[0].tolist()
        with torch.no_grad():
            logits = model(**encoding).logits[0]
        probs = torch.softmax(logits, dim=-1)
        pred_ids = probs.argmax(dim=-1).tolist()
        top_scores = probs.max(dim=-1).values.tolist()
        labels = [id2label.get(i, "O") for i in pred_ids]
        return self._decode_bioes(block_id, text, labels, top_scores, offsets)

    def _decode_bioes(
        self,
        block_id: str,
        text: str,
        labels: list[str],
        scores: list[float],
        offsets: list[list[int]],
    ) -> list[Detection]:
        """BIOES → Detection 清單。只保留 `_LABEL_TO_ENTITY` 裡的三類，其餘丟棄。

        對不合法的 BIOES 序列（如缺 B 就出現的 I/E）採防禦性處理：視為新實體起點，
        永不因序列破損而拋出例外或吃掉後續合法實體。
        """
        detections: list[Detection] = []
        cur_start: int | None = None
        cur_end: int | None = None
        cur_type: str = ""
        cur_scores: list[float] = []

        def flush() -> None:
            nonlocal cur_start, cur_end, cur_type, cur_scores
            if cur_start is not None and cur_end is not None:
                entity_type = _LABEL_TO_ENTITY.get(cur_type)
                if entity_type is not None:
                    detections.append(
                        Detection(
                            block_id=block_id,
                            span=Span(
                                start=cur_start, end=cur_end, text=text[cur_start:cur_end]
                            ),
                            entity_type=entity_type,
                            score=min(sum(cur_scores) / len(cur_scores), 1.0),
                            source=DetectionSource.NER,
                            detector_name="ckip",
                        )
                    )
            cur_start, cur_end, cur_type, cur_scores = None, None, "", []

        for label, score, (start, end) in zip(labels, scores, offsets, strict=True):
            if start == end:
                # [CLS]/[SEP]/[PAD] 等特殊 token：offset_mapping 恆為 (0, 0)
                continue
            prefix, etype = _decode_label(label)
            if prefix == "O":
                flush()
            elif prefix in ("B", "S"):
                flush()
                cur_start, cur_end, cur_type = start, end, etype
                cur_scores = [score]
                if prefix == "S":
                    flush()
            elif prefix in ("I", "E"):
                if cur_start is not None and cur_type == etype:
                    cur_end = end
                    cur_scores.append(score)
                else:
                    # 序列破損（沒有對應的 B）：當成新實體起點，不丟例外也不吞掉。
                    flush()
                    cur_start, cur_end, cur_type = start, end, etype
                    cur_scores = [score]
                if prefix == "E":
                    flush()
            else:
                flush()
        flush()

        detections.sort(key=lambda d: (d.span.start, d.span.end))
        return detections

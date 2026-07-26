"""GLiNER multilingual v2.1 的 ONNX Runtime 推論引擎（NER 偵測層預設引擎）。

零 torch / transformers 依賴：只用 `onnxruntime` + `tokenizers`。

實作對照 upstream GLiNER（urchade/GLiNER）的 span 模式前後處理：

前處理
    1. 把文本切成「詞」並保留字元偏移。中日韓文字逐字成詞（見 `split_words`），
       這樣 max_width=12 的 span 列舉才涵蓋得到「宏發精密工業股份有限公司」這種長度。
    2. prompt 格式 `<<ENT>>label1<<ENT>>label2...<<SEP>>` 接在詞序列前面
       （`data_processing/processor.py::BaseProcessor.prepare_inputs`）。
    3. 以 pre-tokenized 模式送進 tokenizer，並產生 `words_mask`：特殊 token / prompt 詞 /
       非首 subtoken 一律 0，其餘填「扣掉 prompt 後的 1-based 詞序」
       （`data_processing/utils.py::prepare_word_mask`，subtoken_pooling="first"）。
    4. `span_idx` 列舉 (start, start+offset) 的**閉區間**詞索引，offset 取 0..max_width-1
       （`data_processing/utils.py::prepare_span_idx`）；`span_mask` 標記 end 未超出詞數者。

後處理
    logits 形狀 (batch, num_words, max_width, num_classes)，sigmoid 後即各 (詞span, 類別)
    的機率；再用 greedy flat-NER 去掉重疊 span（`decoding/decoder.py::BaseDecoder.greedy_search`）。
    span 的字元偏移直接取自步驟 1 保留的詞偏移，因此 `span.text == text[start:end]` 恆成立。
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from safepaste.detect.chunking import chunk_text, merge_chunk_detections
from safepaste.detect.ner.assets import (
    ONNX_RELPATH,
    ONNX_SIZE_MB,
    ensure_gliner_assets,
    gliner_assets_ready,
    gliner_model_dir,
)
from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span

if TYPE_CHECKING:  # pragma: no cover - 型別用，避免 import 期載入 onnxruntime
    import onnxruntime as ort
    from tokenizers import Tokenizer

ProgressCallback = Callable[[float, str], None]

#: GLiNER 標籤字串 → 本案 EntityType。標籤字串會原樣進 prompt，大小寫會影響分數。
DEFAULT_LABELS_MAP: dict[str, EntityType] = {
    "person": EntityType.PERSON,
    "organization": EntityType.ORG,
    "location": EntityType.LOCATION,
}

#: gliner_config.json 的 max_width：span 最長涵蓋 12 個詞。
MAX_WIDTH = 12

#: gliner_config.json 的 max_len：一次推論最多餵 384 個詞，超過要再切窗。
MAX_WORDS_PER_WINDOW = 320
WINDOW_OVERLAP_WORDS = 32

#: 上層契約：超過 500 字先切塊。
CHUNK_MAX_CHARS = 500
CHUNK_OVERLAP_CHARS = 50

_ENT_TOKEN = "<<ENT>>"
_SEP_TOKEN = "<<SEP>>"

# upstream 的 WhitespaceTokenSplitter：`\w+`（含底線 / 連字號串接）或任一非空白字元。
_WORD_RE = re.compile(r"\w+(?:[-_]\w+)*|\S")

# 中日韓文字（含擴充 A、相容表意文字、假名、諺文）：這些字之間沒有空白，逐字成詞。
_CJK_RE = re.compile(
    "[㐀-䶿一-鿿豈-﫿぀-ヿ가-힯々〆]"
)


@dataclass(frozen=True)
class Word:
    """一個「詞」與它在原文的半開區間字元偏移。"""

    text: str
    start: int
    end: int


def split_words(text: str) -> list[Word]:
    """切詞並保留字元偏移；CJK 逐字成詞，其餘沿用 upstream 的 whitespace 規則。

    upstream 預設的 whitespace splitter 會把「王小明在宏發精密工業股份有限公司上班」整串
    當成一個詞，span 列舉就只剩「整串」與「整串+標點」兩種選擇，中文完全偵測不到；
    逐字成詞後 span 才有辦法落在真正的實體邊界上。
    """
    words: list[Word] = []
    for match in _WORD_RE.finditer(text):
        token, base = match.group(), match.start()
        buffer_start: int | None = None
        for offset, char in enumerate(token):
            if _CJK_RE.match(char):
                if buffer_start is not None:
                    words.append(Word(token[buffer_start:offset], base + buffer_start, base + offset))
                    buffer_start = None
                words.append(Word(char, base + offset, base + offset + 1))
            elif buffer_start is None:
                buffer_start = offset
        if buffer_start is not None:
            words.append(Word(token[buffer_start:], base + buffer_start, base + len(token)))
    return words


def _window_ranges(num_words: int) -> list[tuple[int, int]]:
    """把詞序列切成不超過模型 max_len 的視窗（半開區間），相鄰視窗重疊。"""
    if num_words <= MAX_WORDS_PER_WINDOW:
        return [(0, num_words)]
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < num_words:
        end = min(start + MAX_WORDS_PER_WINDOW, num_words)
        ranges.append((start, end))
        if end >= num_words:
            break
        start = end - WINDOW_OVERLAP_WORDS
    return ranges


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x, dtype=np.float64))


def _greedy_flat_spans(
    candidates: list[tuple[int, int, str, float]],
) -> list[tuple[int, int, str, float]]:
    """flat NER：分數由高到低貪婪取用，與已選 span 重疊者丟棄。"""
    chosen: list[tuple[int, int, str, float]] = []
    for cand in sorted(candidates, key=lambda c: (-c[3], c[0], c[1])):
        start, end = cand[0], cand[1]
        if any(start <= other[1] and other[0] <= end for other in chosen):
            continue
        chosen.append(cand)
    return chosen


class GlinerOnnxEngine:
    """GLiNER multilingual v2.1（ONNX fp16）zero-shot NER 引擎。"""

    engine_id = "gliner"
    display_name = "GLiNER multilingual v2.1（ONNX）"
    license = "Apache-2.0"
    download_size_mb = ONNX_SIZE_MB

    def __init__(
        self,
        labels_map: dict[str, EntityType] | None = None,
        threshold: float = 0.4,
    ) -> None:
        self.labels_map = dict(labels_map) if labels_map else dict(DEFAULT_LABELS_MAP)
        self.threshold = threshold
        self._labels: list[str] = list(self.labels_map)
        self._session: ort.InferenceSession | None = None
        self._tokenizer: Tokenizer | None = None
        self._lock = threading.Lock()

    # ---- NerEngine protocol -------------------------------------------------

    def is_available(self) -> bool:
        """模型檔是否齊全（不載入 session，純檔案檢查）。"""
        return gliner_assets_ready()

    def ensure_installed(self, progress_cb: ProgressCallback | None = None) -> None:
        ensure_gliner_assets(progress_cb)

    def predict(self, block_id: str, text: str) -> list[Detection]:
        """對 `text` 做 NER；超過 500 字會先切塊再把偏移合併回全文座標。"""
        if not text.strip():
            return []
        if len(text) <= CHUNK_MAX_CHARS:
            return self._predict_one(block_id, text)
        chunks = chunk_text(text, CHUNK_MAX_CHARS, CHUNK_OVERLAP_CHARS)
        return merge_chunk_detections(
            [(offset, self._predict_one(block_id, chunk)) for offset, chunk in chunks]
        )

    # ---- 內部 ---------------------------------------------------------------

    def _ensure_session(self) -> tuple[ort.InferenceSession, Tokenizer]:
        """lazy 載入並快取 session / tokenizer（首次載入約數百 MB，之後重用）。"""
        with self._lock:
            if self._session is None or self._tokenizer is None:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                model_dir: Path = gliner_model_dir()
                onnx_path = model_dir / ONNX_RELPATH
                tokenizer_path = model_dir / "tokenizer.json"
                if not onnx_path.is_file() or not tokenizer_path.is_file():
                    raise FileNotFoundError(
                        f"GLiNER 模型不完整：{model_dir}。請先呼叫 ensure_installed()。"
                    )
                options = ort.SessionOptions()
                options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                self._session = ort.InferenceSession(
                    str(onnx_path), options, providers=["CPUExecutionProvider"]
                )
                self._tokenizer = Tokenizer.from_file(str(tokenizer_path))
            return self._session, self._tokenizer

    def _build_feeds(self, words: Sequence[Word], tokenizer: Tokenizer) -> dict[str, np.ndarray]:
        prompt: list[str] = []
        for label in self._labels:
            prompt.extend((_ENT_TOKEN, label))
        prompt.append(_SEP_TOKEN)
        prompt_len = len(prompt)

        encoding = tokenizer.encode(prompt + [w.text for w in words], is_pretokenized=True)
        words_mask: list[int] = []
        previous: int | None = None
        seen = 0
        for word_id in encoding.word_ids:
            if word_id is None:
                words_mask.append(0)
            else:
                is_first_subtoken = word_id != previous
                if is_first_subtoken:
                    seen += 1
                keep = is_first_subtoken and seen > prompt_len
                words_mask.append(seen - prompt_len if keep else 0)
            previous = word_id

        num_words = len(words)
        starts = np.repeat(np.arange(num_words, dtype=np.int64), MAX_WIDTH)
        offsets = np.tile(np.arange(MAX_WIDTH, dtype=np.int64), num_words)
        span_idx = np.stack([starts, starts + offsets], axis=1)
        span_mask = span_idx[:, 1] <= num_words - 1

        return {
            "input_ids": np.asarray([encoding.ids], dtype=np.int64),
            "attention_mask": np.asarray([encoding.attention_mask], dtype=np.int64),
            "words_mask": np.asarray([words_mask], dtype=np.int64),
            "text_lengths": np.asarray([[num_words]], dtype=np.int64),
            "span_idx": span_idx[None, :, :],
            "span_mask": span_mask[None, :],
        }

    def _score_window(
        self, words: Sequence[Word], session: Any, tokenizer: Tokenizer
    ) -> Iterable[tuple[int, int, str, float]]:
        """回傳 (char_start, char_end, label, score)，偏移為原文座標。"""
        if not words:
            return []
        logits = session.run(["logits"], self._build_feeds(words, tokenizer))[0]
        probs = _sigmoid(logits[0])  # (num_words, max_width, num_classes)
        num_words = len(words)
        hits = np.argwhere(probs > self.threshold)
        out: list[tuple[int, int, str, float]] = []
        for start_idx, width_idx, class_idx in hits:
            end_idx = int(start_idx) + int(width_idx)
            if end_idx >= num_words or class_idx >= len(self._labels):
                continue
            out.append(
                (
                    words[int(start_idx)].start,
                    words[end_idx].end,
                    self._labels[int(class_idx)],
                    float(probs[start_idx, width_idx, class_idx]),
                )
            )
        return out

    def _predict_one(self, block_id: str, text: str) -> list[Detection]:
        words = split_words(text)
        if not words:
            return []
        session, tokenizer = self._ensure_session()
        candidates: list[tuple[int, int, str, float]] = []
        for begin, end in _window_ranges(len(words)):
            candidates.extend(self._score_window(words[begin:end], session, tokenizer))

        detections: list[Detection] = []
        for start, stop, label, score in _greedy_flat_spans(candidates):
            entity_type = self.labels_map.get(label)
            if entity_type is None:
                continue
            detections.append(
                Detection(
                    block_id=block_id,
                    span=Span(start=start, end=stop, text=text[start:stop]),
                    entity_type=entity_type,
                    score=min(score, 1.0),
                    source=DetectionSource.NER,
                    detector_name="gliner",
                )
            )
        detections.sort(key=lambda d: (d.span.start, d.span.end))
        return detections

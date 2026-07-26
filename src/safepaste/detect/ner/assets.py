"""GLiNER multilingual v2.1 ONNX 模型資產：檢查本機是否齊全，缺檔就從 Hugging Face 下載。

模型放在 `get_config().models_dir / "gliner_multi-v2.1"`，維持與 Hugging Face repo
相同的相對路徑（含 `onnx/` 子目錄），下載來源為
`https://huggingface.co/<GLINER_MODEL_ID>/resolve/main/<相對路徑>`。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

from safepaste.config import get_config
from safepaste.constants import GLINER_MODEL_ID

ProgressCallback = Callable[[float, str], None]

MODEL_DIR_NAME = "gliner_multi-v2.1"
HF_RESOLVE_BASE = f"https://huggingface.co/{GLINER_MODEL_ID}/resolve/main"

#: ONNX 權重相對路徑（fp16，約 553 MB）。
#:
#: 刻意不用 repo 內的 `model_quantized.onnx` / `model_uint8.onnx`（int8，約 333 MB）：
#: 骨幹 mDeBERTa-v3 的 disentangled attention 對 int8 動態量化極度敏感，實測同一組前處理下
#: 「John Smith works at Acme Corporation in Paris.」的 person 分數 fp32 = 0.989、int8 = 0.188，
#: 中文三句更是全數低於 0.16（等於偵測不到）。fp16 與 fp32 的分數差在 0.005 以內，
#: 而且載入更快（14 秒 vs 77 秒）、推論更快（約 1.9 秒 vs 5.2 秒 / 短句），因此以 fp16 為準。
ONNX_RELPATH = "onnx/model_fp16.onnx"

#: fp16 權重大小（MB），供 UI 顯示下載量。
ONNX_SIZE_MB = 553

#: 模型目錄要齊全的檔案（相對於模型目錄）。
#: 推論實際只讀 `tokenizer.json` 與 ONNX 權重；其餘是模型卡 / 詞彙表正本，
#: 一併留著才能離線重建 tokenizer 與核對 max_width、max_len 等超參數。
REQUIRED_FILES: tuple[str, ...] = (
    "config.json",
    "gliner_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "added_tokens.json",
    ONNX_RELPATH,
)

_DOWNLOAD_TIMEOUT = httpx.Timeout(30.0, read=300.0)
_CHUNK_BYTES = 1 << 20


def gliner_model_dir() -> Path:
    """模型目錄（不保證存在）。"""
    return get_config().models_dir / MODEL_DIR_NAME


def missing_gliner_assets() -> list[str]:
    """回傳尚缺的檔案相對路徑（空 list = 齊全）。"""
    base = gliner_model_dir()
    return [rel for rel in REQUIRED_FILES if not (base / rel).is_file()]


def gliner_assets_ready() -> bool:
    return not missing_gliner_assets()


def _download_one(client: httpx.Client, rel: str, dest: Path, on_bytes: Callable[[int, int], None]) -> None:
    """串流下載單一檔案；先寫 .part 再改名，避免半截檔被當成完成。"""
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


def ensure_gliner_assets(progress_cb: ProgressCallback | None = None) -> Path:
    """確保模型檔齊全，缺的就下載，回傳模型目錄。

    Args:
        progress_cb: `(fraction, message)`，fraction 為 0.0-1.0 的整體進度。

    Returns:
        模型目錄路徑。

    Raises:
        httpx.HTTPError: 下載失敗（網路或 404）。
    """
    base = gliner_model_dir()
    missing = missing_gliner_assets()
    if not missing:
        if progress_cb is not None:
            progress_cb(1.0, "GLiNER 模型已就緒")
        return base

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
        progress_cb(1.0, "GLiNER 模型下載完成")
    return base

"""GLiNER ONNX 引擎冒煙測試：跑三句繁中，印出偵測結果與耗時。

用法：
    uv run python scripts/gliner_smoke.py            # 模型缺檔就直接報告 DEGRADED
    uv run python scripts/gliner_smoke.py --download # 模型缺檔時自動下載
"""

from __future__ import annotations

import argparse
import sys
import time

from safepaste.detect.ner.assets import missing_gliner_assets
from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

SENTENCES = [
    "王小明在宏發精密工業股份有限公司上班。",
    "請聯絡林經理，地址是新竹科學園區。",
    "本季營收成長百分之十二。",
]


def _progress(fraction: float, message: str) -> None:
    print(f"  [{fraction:6.1%}] {message}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="GLiNER ONNX 引擎冒煙測試")
    parser.add_argument("--download", action="store_true", help="模型缺檔時自動下載")
    parser.add_argument("--threshold", type=float, default=0.4, help="偵測門檻（預設 0.4）")
    args = parser.parse_args()

    engine = GlinerOnnxEngine(threshold=args.threshold)

    if not engine.is_available():
        if not args.download:
            print("DEGRADED: GLiNER 模型檔不齊全，NER 走降級路徑。")
            print("缺少：" + ", ".join(missing_gliner_assets()))
            print(f"補檔請跑：uv run python {sys.argv[0]} --download")
            return 0
        print(f"下載 GLiNER 模型（約 {engine.download_size_mb} MB）…")
        engine.ensure_installed(_progress)

    print(f"引擎：{engine.display_name}（{engine.license}, {engine.download_size_mb} MB）")
    print(f"標籤：{engine.labels_map}")
    print(f"門檻：{engine.threshold}")

    warm_start = time.perf_counter()
    engine.predict("warmup", "測試")
    print(f"載入 + 暖機：{time.perf_counter() - warm_start:.1f}s\n")

    total_hits = 0
    for index, sentence in enumerate(SENTENCES, start=1):
        started = time.perf_counter()
        detections = engine.predict(f"s{index}", sentence)
        elapsed = time.perf_counter() - started
        total_hits += len(detections)
        print(f"[{index}] {sentence}")
        print(f"    耗時 {elapsed * 1000:.0f} ms，偵測 {len(detections)} 筆")
        for det in detections:
            span = det.span
            consistent = span.text == sentence[span.start : span.end]
            print(
                f"    - {det.entity_type.value:<9} {det.score:.3f} "
                f"[{span.start}:{span.end}] {span.text!r} 偏移一致={consistent}"
            )
        if not detections:
            print("    -（無偵測）")
        print()

    print(f"OK: 共 {total_hits} 筆偵測。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

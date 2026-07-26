"""偵測與複核引擎的組裝：依設定與可用性回傳 orchestrator 需要的元件。

任一引擎不可用時回 None，orchestrator 會走降級路徑並標記 degraded flag。
"""

from __future__ import annotations

import logging

from safepaste.config import get_config
from safepaste.constants import LLM_MODEL_BY_RAM
from safepaste.detect.registry import build_default_detectors

log = logging.getLogger(__name__)

# 使用者設定（單機工具，記憶體即可；改動由 /api/settings 寫入）
_settings: dict[str, object] = {
    "ner_engine": "gliner",
    "llm_model": "",
    "llm_enabled": True,
    "person_prefix": "客戶",
    "language": "zh_TW",
}


def get_settings() -> dict[str, object]:
    if not _settings["llm_model"]:
        _settings["llm_model"] = recommended_llm_model()
    return dict(_settings)


def update_settings(patch: dict[str, object]) -> dict[str, object]:
    for key, value in patch.items():
        if key in _settings and value is not None:
            _settings[key] = value
    return get_settings()


def total_ram_gb() -> int:
    import subprocess

    try:
        out = subprocess.run(
            ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5
        )
        if out.returncode == 0 and out.stdout.strip().isdigit():
            return int(out.stdout.strip()) // (1024**3)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        import os

        return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) // (1024**3)
    except (ValueError, OSError, AttributeError):
        return 0


def recommended_llm_model() -> str:
    ram = total_ram_gb()
    for min_gb, model in LLM_MODEL_BY_RAM:
        if ram >= min_gb:
            return model
    return LLM_MODEL_BY_RAM[-1][1]


def build_detectors():
    return build_default_detectors()


def build_ner_engine():
    """回傳可用的 NER 引擎；不可用回 None（上層標 degraded_ner）。"""
    choice = get_settings()["ner_engine"]
    if choice == "off":
        return None
    if choice == "ckip":
        try:
            from safepaste.detect.ner.ckip_hf import CkipHfEngine

            engine = CkipHfEngine()
            if engine.is_available():
                return engine
        except (ImportError, AttributeError, OSError) as exc:
            log.warning("CKIP 引擎不可用：%s", exc)
    try:
        from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

        engine = GlinerOnnxEngine()
        if engine.is_available():
            return engine
        log.warning("GLiNER 權重未就緒，NER 降級")
    except (ImportError, AttributeError, OSError) as exc:
        log.warning("GLiNER 引擎不可用：%s", exc)
    return None


def resolve_model_tag(wanted: str, installed: list[str]) -> str | None:
    """比對模型名，容忍 Ollama 的 tag 後綴。

    設定寫「phi4-mini」，`ollama list` 回「phi4-mini:latest」，直接字串比對會誤判
    為未安裝，讓第三道防線無聲降級。回傳實際可用的完整名稱，找不到回 None。
    """
    if wanted in installed:
        return wanted
    base = wanted.split(":", 1)[0]
    for name in installed:
        if name.split(":", 1)[0] == base:
            return name
    return None


def build_llm_reviewer():
    """回傳可用的本地 LLM 複核器；不可用回 None（上層標 degraded_llm）。"""
    settings = get_settings()
    if not settings["llm_enabled"]:
        return None
    try:
        from safepaste.llm.ollama_client import OllamaClient
        from safepaste.llm.review import OllamaReviewer

        client = OllamaClient(host=get_config().ollama_host)
        if not client.is_running():
            log.warning("Ollama 未執行，LLM 複核降級")
            return None
        model = str(settings["llm_model"]) or recommended_llm_model()
        resolved = resolve_model_tag(model, client.list_models())
        if resolved is None:
            log.warning("模型 %s 未安裝，LLM 複核降級", model)
            return None
        return OllamaReviewer(client, resolved)
    except (ImportError, AttributeError, OSError) as exc:
        log.warning("LLM 複核不可用：%s", exc)
        return None

"""偵測與複核引擎的組裝：依設定與可用性回傳 orchestrator 需要的元件。

任一引擎不可用時回 None，orchestrator 會走降級路徑並標記 degraded flag。
"""

from __future__ import annotations

import logging

from safepaste.config import get_config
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


def recommended_llm_model() -> str:
    """依實體記憶體推薦複核模型。

    偵測邏輯只此一份（wizard.sysinfo），這裡不得再抄一份：曾經各有一份，而這邊那份
    只認 macOS 的 sysctl，Windows 上必定回 0，於是永遠推薦最小的模型，把第三道防線
    無聲降級成低配版本 — 與 resolve_model_tag 修掉的是同一類錯。
    """
    from safepaste.wizard.sysinfo import recommend_llm_model

    return recommend_llm_model()


def build_detectors():
    return build_default_detectors()


def _try_gliner():
    try:
        from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

        engine = GlinerOnnxEngine()
        if engine.is_available():
            return engine
        log.warning("GLiNER 權重未就緒")
    except (ImportError, AttributeError, OSError) as exc:
        log.warning("GLiNER 引擎不可用：%s", exc)
    return None


def _try_ckip():
    try:
        from safepaste.detect.ner.ckip_hf import CkipHfEngine

        engine = CkipHfEngine()
        if engine.is_available():
            return engine
        log.warning("CKIP 權重未就緒")
    except (ImportError, AttributeError, OSError) as exc:
        log.warning("CKIP 引擎不可用：%s", exc)
    return None


def build_ner_engine():
    """回傳可用的 NER 引擎；不可用回 None（上層標 degraded_ner）。

    設定值 "ckip" 的語意是「加上 CKIP」而非「換成 CKIP」：兩個模型的弱點落在不同
    類別（見 detect/ner/composite.py 的數據），二選一會讓某一類的 recall 變差。
    """
    choice = get_settings()["ner_engine"]
    if choice == "off":
        return None

    gliner = _try_gliner()
    if choice != "ckip":
        if gliner is None:
            log.warning("NER 降級：沒有可用的偵測模型")
        return gliner

    ckip = _try_ckip()
    available = [e for e in (gliner, ckip) if e is not None]
    if not available:
        log.warning("NER 降級：沒有可用的偵測模型")
        return None
    if len(available) == 1:
        log.warning("聯集模式只有一個引擎可用，覆蓋率低於預期")
        return available[0]

    from safepaste.detect.ner.composite import CompositeNerEngine

    return CompositeNerEngine(available)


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

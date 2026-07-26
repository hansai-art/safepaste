"""首次安裝精靈狀態機。

原則：每一步都明列「會下載什麼、多大、什麼授權、放哪裡」，同意才動作；
任何自動化失敗都降級為手動指引且流程可續跑；使用者可拒絕 LLM（降級運行）。
"""

from __future__ import annotations

import json
import platform
import threading
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any

from safepaste.config import get_config
from safepaste.wizard import ollama_install, sysinfo


class WizardState(StrEnum):
    WELCOME = "WELCOME"
    SYS_CHECK = "SYS_CHECK"
    CONSENT = "CONSENT"
    OLLAMA_INSTALL = "OLLAMA_INSTALL"
    OLLAMA_START = "OLLAMA_START"
    MODEL_PULL = "MODEL_PULL"
    NER_DOWNLOAD = "NER_DOWNLOAD"
    CKIP_OFFER = "CKIP_OFFER"
    VERIFY = "VERIFY"
    DONE = "DONE"


# 每個下載元件的公開資訊（同意頁顯示用）
COMPONENTS: list[dict[str, str]] = [
    {
        "key": "ollama",
        "name": "Ollama",
        "size": "約 200 MB",
        "license": "MIT",
        "location": "~/Applications/Ollama.app",
        "purpose": "在你的電腦上執行複核模型（第三道防線）",
    },
    {
        "key": "llm",
        "name": "複核模型（依記憶體推薦）",
        "size": "2.5 - 7.6 GB",
        "license": "Apache-2.0 或 MIT",
        "location": "~/.ollama/models",
        "purpose": "讀替換後的文件，找漏網敏感資訊與再識別風險",
    },
    {
        "key": "ner",
        "name": "GLiNER 偵測模型",
        "size": "約 553 MB",
        "license": "Apache-2.0",
        "location": "~/.safepaste/models",
        "purpose": "辨識人名、公司名、地名（第一道防線）",
    },
]

CKIP_INFO = {
    "name": "CKIP 中文 NER 模型（中央研究院）",
    "size": "約 407 MB",
    "license": "GPL-3.0",
    "location": "~/.safepaste/models",
    "purpose": "繁體中文辨識加強版。授權為 GPL-3.0，與本工具的 MIT 授權不同，需另行同意。",
}


class WizardMachine:
    """狀態機。長時間動作在背景執行緒跑，status() 隨時可查進度。"""

    def __init__(self, state_path: Path | None = None) -> None:
        self.state_path = state_path or get_config().wizard_state_path
        self.state = WizardState.WELCOME
        self.progress = 0.0
        self.message = ""
        self.degraded_llm = False
        self.detail: dict[str, str] = {}
        self.skipped: list[str] = []
        self._busy = False
        self._error = ""
        self._load()

    # ---- 持久化 ----
    def _load(self) -> None:
        if not self.state_path.exists():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.state = WizardState(data.get("state", WizardState.WELCOME))
            self.degraded_llm = bool(data.get("degraded_llm", False))
            self.skipped = list(data.get("skipped", []))
        except (json.JSONDecodeError, ValueError, OSError):
            self.state = WizardState.WELCOME

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": self.state.value,
            "degraded_llm": self.degraded_llm,
            "skipped": self.skipped,
        }
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    # ---- 查詢 ----
    def status(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "progress": self.progress,
            "message": self._error or self.message,
            "actions": self._actions(),
            "degraded_llm": self.degraded_llm,
            "detail": self.detail,
        }

    def _actions(self) -> list[str]:
        if self._busy:
            return []
        match self.state:
            case WizardState.WELCOME:
                return ["next"]
            case WizardState.SYS_CHECK:
                return ["next"]
            case WizardState.CONSENT:
                return ["agree", "skip_llm"]
            case WizardState.OLLAMA_INSTALL:
                return ["install", "manual_done", "skip_llm"]
            case WizardState.OLLAMA_START:
                return ["start", "skip_llm"]
            case WizardState.MODEL_PULL:
                return ["pull", "skip_llm"]
            case WizardState.NER_DOWNLOAD:
                return ["download", "skip"]
            case WizardState.CKIP_OFFER:
                return ["accept_gpl", "skip"]
            case WizardState.VERIFY:
                return ["verify"]
            case WizardState.DONE:
                return ["restart"]
        return []

    # ---- 動作 ----
    def advance(self, action: str, payload: dict[str, str] | None = None) -> dict[str, Any]:
        payload = payload or {}
        self._error = ""
        if self._busy:
            return self.status()

        if action == "skip_llm":
            self.degraded_llm = True
            self.skipped.append("llm")
            self._goto(WizardState.NER_DOWNLOAD, "已略過本地複核模型，第三道防線將停用")
            return self.status()

        handler = getattr(self, f"_do_{self.state.value.lower()}", None)
        if handler is None:
            return self.status()
        handler(action, payload)
        return self.status()

    def _goto(self, state: WizardState, message: str = "", progress: float = 0.0) -> None:
        self.state = state
        self.message = message
        self.progress = progress
        self._save()

    def _background(self, fn: Callable[[], None]) -> None:
        def wrapper() -> None:
            self._busy = True
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 - 精靈任何失敗都轉為可讀訊息
                self._error = str(exc)
            finally:
                self._busy = False

        threading.Thread(target=wrapper, daemon=True).start()

    # ---- 各步驟 ----
    def _do_welcome(self, action: str, _payload: dict[str, str]) -> None:
        if action == "next":
            self.detail = sysinfo.system_report()
            self._goto(WizardState.SYS_CHECK, "系統檢查完成")

    def _do_sys_check(self, action: str, _payload: dict[str, str]) -> None:
        if action == "next":
            self.detail = {
                "components": json.dumps(COMPONENTS, ensure_ascii=False),
                "recommended_model": sysinfo.recommend_llm_model(),
            }
            self._goto(WizardState.CONSENT, "請確認將安裝的元件")

    def _do_consent(self, action: str, _payload: dict[str, str]) -> None:
        if action != "agree":
            return
        if ollama_install.is_installed():
            self.skipped.append("ollama_install")
            self._goto(WizardState.OLLAMA_START, "偵測到已安裝 Ollama，略過下載")
        else:
            self._goto(WizardState.OLLAMA_INSTALL, "準備下載 Ollama")

    def _do_ollama_install(self, action: str, _payload: dict[str, str]) -> None:
        if action == "manual_done":
            if ollama_install.is_installed():
                self._goto(WizardState.OLLAMA_START, "已偵測到 Ollama")
            else:
                self._error = "仍未偵測到 Ollama，請確認安裝完成"
                self.detail = ollama_install.manual_instructions()
            return
        if action != "install":
            return

        def job() -> None:
            try:
                ollama_install.install(self._progress)
            except ollama_install.OllamaInstallError as exc:
                self.detail = ollama_install.manual_instructions()
                raise RuntimeError(f"自動安裝失敗，請改用手動安裝：{exc}") from exc

            if platform.system() == "Windows":
                # Windows 沒有經查證可信的靜默安裝管道：install() 只負責下載並開啟
                # 安裝視窗，留在 OLLAMA_INSTALL 狀態等使用者點完精靈後按「我裝好了」
                # （manual_done action，會重新用 is_installed() 偵測）。
                self.message = ollama_install.WINDOWS_INSTALL_LAUNCHED_MSG
                self.progress = 1.0
            else:
                self._goto(WizardState.OLLAMA_START, "Ollama 安裝完成", 1.0)

        self._background(job)

    def _do_ollama_start(self, action: str, _payload: dict[str, str]) -> None:
        if action != "start":
            return

        def job() -> None:
            if ollama_install.start_server(self._progress):
                self._goto(WizardState.MODEL_PULL, "Ollama 已就緒", 1.0)
            else:
                raise RuntimeError("Ollama 啟動逾時，請手動開啟 Ollama 應用程式後再試")

        self._background(job)

    def _do_model_pull(self, action: str, payload: dict[str, str]) -> None:
        if action != "pull":
            return
        model = payload.get("model") or sysinfo.recommend_llm_model()

        def job() -> None:
            from safepaste.llm.ollama_client import OllamaClient

            client = OllamaClient()
            client.pull(model, lambda frac, msg: self._progress(frac, msg))
            self._goto(WizardState.NER_DOWNLOAD, f"{model} 下載完成", 1.0)

        self._background(job)

    def _do_ner_download(self, action: str, _payload: dict[str, str]) -> None:
        if action == "skip":
            self.skipped.append("ner")
            self._goto(WizardState.CKIP_OFFER, "已略過 GLiNER 偵測模型")
            return
        if action != "download":
            return

        def job() -> None:
            from safepaste.detect.ner.assets import ensure_gliner_assets

            ensure_gliner_assets(self._progress)
            self.detail = dict(CKIP_INFO)
            self._goto(WizardState.CKIP_OFFER, "偵測模型就緒", 1.0)

        self._background(job)

    def _do_ckip_offer(self, action: str, _payload: dict[str, str]) -> None:
        if action == "skip":
            self._goto(WizardState.VERIFY, "略過 CKIP 選配")
            return
        if action != "accept_gpl":
            return

        def job() -> None:
            from safepaste.detect.ner.ckip_hf import CkipHfEngine

            CkipHfEngine().ensure_installed(self._progress)
            self._goto(WizardState.VERIFY, "CKIP 模型就緒", 1.0)

        self._background(job)

    def _do_verify(self, action: str, _payload: dict[str, str]) -> None:
        if action != "verify":
            return

        def job() -> None:
            from safepaste.server.engines import build_llm_reviewer, build_ner_engine

            ner = build_ner_engine()
            llm = None if self.degraded_llm else build_llm_reviewer()
            self.detail = {
                "ner": "就緒" if ner else "未啟用",
                "llm": "就緒" if llm else "未啟用",
                "defense_lines": "4" if (ner and llm) else ("3" if ner or llm else "2"),
            }
            if llm is None:
                self.degraded_llm = True
            self._goto(WizardState.DONE, "設定完成", 1.0)

        self._background(job)

    def _do_done(self, action: str, _payload: dict[str, str]) -> None:
        if action == "restart":
            self.degraded_llm = False
            self.skipped = []
            self._goto(WizardState.WELCOME, "")

    def _progress(self, fraction: float, message: str) -> None:
        self.progress = max(0.0, min(1.0, fraction))
        self.message = message


_machine: WizardMachine | None = None


def get_machine() -> WizardMachine:
    global _machine
    if _machine is None:
        _machine = WizardMachine()
    return _machine


def reset_machine() -> None:
    global _machine
    _machine = None

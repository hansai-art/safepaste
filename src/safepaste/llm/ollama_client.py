"""Ollama REST client：自己包 REST（禁用 ollama 套件），只依賴 httpx + pydantic。"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from safepaste.constants import OLLAMA_HOST

T = TypeVar("T", bound=BaseModel)

_RETRY_HINT = "\n\n（注意：上次輸出不是合法 JSON，請嚴格依 schema 輸出。）"


class OllamaUnavailableError(RuntimeError):
    """連不上 Ollama，或 Ollama 回應非預期狀態。"""


class OllamaModelMissingError(RuntimeError):
    """指定模型不存在（HTTP 404）。"""


class OllamaStructuredError(RuntimeError):
    """chat_structured 連續兩次都無法解析出合法的 schema JSON。"""


class OllamaClient:
    def __init__(self, host: str = OLLAMA_HOST, timeout: float = 180.0) -> None:
        self.host = host.rstrip("/")
        self.timeout = timeout
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(base_url=self.host, timeout=self.timeout)
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def is_running(self) -> bool:
        try:
            resp = self.client.get("/api/version")
        except httpx.HTTPError:
            return False
        return resp.status_code == 200

    def version(self) -> str:
        try:
            resp = self.client.get("/api/version")
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"連不上 Ollama（{self.host}）：{exc}") from exc
        self._raise_for_status(resp)
        return str(resp.json().get("version", ""))

    def list_models(self) -> list[str]:
        try:
            resp = self.client.get("/api/tags")
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"連不上 Ollama（{self.host}）：{exc}") from exc
        self._raise_for_status(resp)
        data = resp.json()
        return [m["name"] for m in data.get("models", [])]

    def pull(
        self,
        model: str,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        """POST /api/pull（stream=True），逐行 JSON 進度回呼。"""
        try:
            with self.client.stream(
                "POST", "/api/pull", json={"model": model, "stream": True}
            ) as resp:
                self._raise_for_status(resp, model=model)
                for line in resp.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if progress_cb is not None:
                        progress_cb(data)
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"連不上 Ollama（{self.host}）：{exc}") from exc

    def chat_structured(
        self,
        model: str,
        system: str,
        user: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> T:
        """POST /api/chat，format=schema JSON schema，stream=False；壞 JSON 重試 1 次。"""
        format_schema = schema.model_json_schema()
        content = self._chat_once(model, system, user, format_schema, temperature)
        try:
            return schema.model_validate_json(content)
        except (ValidationError, ValueError):
            pass

        retry_content = self._chat_once(
            model, system, user + _RETRY_HINT, format_schema, temperature
        )
        try:
            return schema.model_validate_json(retry_content)
        except (ValidationError, ValueError) as exc:
            raise OllamaStructuredError(
                f"model={model} 連續兩次輸出都不是合法的 schema JSON"
            ) from exc

    def _chat_once(
        self,
        model: str,
        system: str,
        user: str,
        format_schema: dict[str, Any],
        temperature: float,
    ) -> str:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": format_schema,
            "stream": False,
            "options": {"temperature": temperature},
        }
        try:
            resp = self.client.post("/api/chat", json=payload)
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"連不上 Ollama（{self.host}）：{exc}") from exc
        self._raise_for_status(resp, model=model)
        data = resp.json()
        return str(data["message"]["content"])

    def _raise_for_status(self, resp: httpx.Response, model: str | None = None) -> None:
        if resp.status_code == 404:
            detail = f"：{model}" if model else ""
            raise OllamaModelMissingError(f"模型不存在{detail}")
        if resp.status_code >= 400:
            raise OllamaUnavailableError(f"Ollama 回應異常：HTTP {resp.status_code}")

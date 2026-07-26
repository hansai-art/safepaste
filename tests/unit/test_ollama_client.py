"""OllamaClient 測試：httpx.MockTransport 模擬 Ollama REST 端點。"""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from safepaste.llm.ollama_client import (
    OllamaClient,
    OllamaModelMissingError,
    OllamaStructuredError,
    OllamaUnavailableError,
)


class _Sample(BaseModel):
    value: str


def _client(handler) -> OllamaClient:
    client = OllamaClient(host="http://test-host", timeout=5.0)
    client._client = httpx.Client(transport=httpx.MockTransport(handler), base_url=client.host)
    return client


class TestIsRunning:
    def test_true_when_200(self):
        def handler(request):
            assert request.url.path == "/api/version"
            return httpx.Response(200, json={"version": "0.5.0"})

        assert _client(handler).is_running() is True

    def test_false_when_non_200(self):
        def handler(request):
            return httpx.Response(500)

        assert _client(handler).is_running() is False

    def test_false_when_connection_error(self):
        def handler(request):
            raise httpx.ConnectError("boom", request=request)

        assert _client(handler).is_running() is False


class TestVersion:
    def test_returns_version_string(self):
        def handler(request):
            return httpx.Response(200, json={"version": "0.5.1"})

        assert _client(handler).version() == "0.5.1"

    def test_unavailable_on_connection_error(self):
        def handler(request):
            raise httpx.ConnectError("boom", request=request)

        with pytest.raises(OllamaUnavailableError):
            _client(handler).version()


class TestListModels:
    def test_returns_model_names(self):
        def handler(request):
            assert request.url.path == "/api/tags"
            return httpx.Response(
                200,
                json={"models": [{"name": "phi4-mini"}, {"name": "gemma4:12b"}]},
            )

        assert _client(handler).list_models() == ["phi4-mini", "gemma4:12b"]


class TestChatStructured:
    def test_success_first_try(self):
        def handler(request):
            body = json.loads(request.content)
            assert body["model"] == "test-model"
            assert body["stream"] is False
            assert body["format"] == _Sample.model_json_schema()
            return httpx.Response(
                200,
                json={"message": {"content": json.dumps({"value": "ok"})}},
            )

        client = _client(handler)
        result = client.chat_structured(
            model="test-model", system="sys", user="usr", schema=_Sample
        )
        assert result == _Sample(value="ok")

    def test_retries_once_then_succeeds(self):
        calls: list[httpx.Request] = []

        def handler(request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(200, json={"message": {"content": "不是JSON"}})
            body = json.loads(request.content)
            assert "上次輸出不是合法 JSON" in body["messages"][-1]["content"]
            return httpx.Response(
                200, json={"message": {"content": json.dumps({"value": "second"})}}
            )

        client = _client(handler)
        result = client.chat_structured(
            model="test-model", system="sys", user="usr", schema=_Sample
        )
        assert result == _Sample(value="second")
        assert len(calls) == 2

    def test_raises_after_two_failures(self):
        def handler(request):
            return httpx.Response(200, json={"message": {"content": "還是不是JSON"}})

        client = _client(handler)
        with pytest.raises(OllamaStructuredError):
            client.chat_structured(model="test-model", system="sys", user="usr", schema=_Sample)

    def test_404_raises_model_missing(self):
        def handler(request):
            return httpx.Response(404)

        client = _client(handler)
        with pytest.raises(OllamaModelMissingError):
            client.chat_structured(
                model="missing-model", system="sys", user="usr", schema=_Sample
            )


class TestPull:
    def test_progress_callback_receives_each_line(self):
        lines = [
            {"status": "pulling manifest"},
            {"status": "downloading", "completed": 50, "total": 100},
            {"status": "success"},
        ]
        body = "\n".join(json.dumps(line) for line in lines).encode()

        def handler(request):
            assert request.url.path == "/api/pull"
            return httpx.Response(200, content=body)

        client = _client(handler)
        received: list[dict] = []
        client.pull("phi4-mini", progress_cb=received.append)
        assert received == lines

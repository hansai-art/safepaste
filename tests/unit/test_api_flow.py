"""API 全流程測試：建專案 → 上傳 → 跑管線 → 複核 → 匯出擋門 → 核可 → 匯出 → 還原。"""

from __future__ import annotations

import asyncio

import pytest

from safepaste.server.state import reset_state
from safepaste.wizard.machine import reset_machine


@pytest.fixture(autouse=True)
def _clean_state(app_config):
    reset_state()
    reset_machine()
    yield
    reset_state()
    reset_machine()


@pytest.fixture
def no_engines(monkeypatch):
    """關閉 NER 與 LLM，測試純 regex 路徑（CI 無模型、無 Ollama）。"""
    monkeypatch.setattr("safepaste.server.api.documents.build_ner_engine", lambda: None)
    monkeypatch.setattr("safepaste.server.api.documents.build_llm_reviewer", lambda: None)


SAMPLE = "客服信箱 service@fake-example.tw，統編 04595257，手機 0912-345-678。"


def _wait_run(client, run_id, timeout=10.0):
    """輪詢至 run 進入終態。"""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["stage"] in ("await_human", "done", "error"):
            return body
        time.sleep(0.05)
    raise AssertionError("run 逾時未完成")


class TestFullFlow:
    def test_upload_run_review_export_restore(self, api_client, no_engines, tmp_path):
        project = api_client.post("/api/projects", json={"name": "測試專案"}).json()
        pid = project["project_id"]

        src = tmp_path / "memo.txt"
        src.write_text(SAMPLE, encoding="utf-8")
        with src.open("rb") as fh:
            upload = api_client.post(
                f"/api/projects/{pid}/documents", files={"file": ("memo.txt", fh, "text/plain")}
            ).json()
        assert upload["can_roundtrip"] is True
        assert upload["block_count"] >= 1

        doc_id = upload["doc_id"]
        run_id = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/run").json()["run_id"]
        status = _wait_run(api_client, run_id)
        assert status["stage"] == "await_human"
        assert status["run"]["degraded_ner"] is True
        assert status["run"]["degraded_llm"] is True

        review = api_client.get(f"/api/projects/{pid}/documents/{doc_id}/review").json()
        assert review["pending_count"] > 0
        assert review["degraded_llm"] is True
        # 第二道防線的補抓紀錄必須原樣傳到複核頁：那是偵測層漏抓的證據，
        # 只在進度列閃一則訊息等於沒有，複核者到了複核頁就再也看不到
        assert review["sweep_fixed"] == status["run"]["sweep_fixed"]
        # 複核頁顯示原文 + 標記（判斷偵測對不對），敏感字串應被標成待複核 segment
        marked = {
            seg["text"]
            for b in review["blocks"]
            for seg in b["segments"]
            if seg["kind"] == "pending"
        }
        assert "service@fake-example.tw" in marked
        assert "04595257" in marked

        # 而「AI 會看到什麼」由 /text 呈現：那裡必須零殘留
        preview = api_client.get(f"/api/projects/{pid}/documents/{doc_id}/text")
        assert preview.status_code == 409  # pending 未清，預覽也擋

        # pending 未清 → 匯出被擋（409）
        blocked = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/export")
        assert blocked.status_code == 409

        for entry in review["entries"]:
            api_client.post(
                f"/api/projects/{pid}/entities/{entry['entity_id']}/action?doc_id={doc_id}",
                json={"action": "approve"},
            )

        # 核可後預覽可取得，且零殘留
        preview = api_client.get(f"/api/projects/{pid}/documents/{doc_id}/text")
        assert preview.status_code == 200
        assert "service@fake-example.tw" not in preview.text
        assert "04595257" not in preview.text

        exported = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/export")
        assert exported.status_code == 200
        download_url = exported.json()["download_url"]
        content = api_client.get(download_url).text
        assert "service@fake-example.tw" not in content
        assert "04595257" not in content

        # 模擬 AI 回覆：把代碼揉進新句子後還原
        codes = [e["code"] for e in review["entries"]]
        ai_reply = "、".join(f"關於 {code} 的部分我建議再確認。" for code in codes)
        restored = api_client.post(
            "/api/restore", json={"project_id": pid, "text": ai_reply}
        ).json()
        assert "service@fake-example.tw" in restored["restored_text"]
        assert "04595257" in restored["restored_text"]
        assert sum(restored["replaced_counts"].values()) == len(codes)


class TestGuards:
    def test_unknown_project_404(self, api_client):
        assert api_client.get("/api/projects/nope/documents/x/review").status_code == 404

    def test_unsupported_format_400(self, api_client, tmp_path):
        pid = api_client.post("/api/projects", json={"name": "p"}).json()["project_id"]
        bad = tmp_path / "a.exe"
        bad.write_bytes(b"x")
        with bad.open("rb") as fh:
            res = api_client.post(
                f"/api/projects/{pid}/documents", files={"file": ("a.exe", fh, "application/x")}
            )
        assert res.status_code == 400

    def test_manual_detection_adds_entity(self, api_client, no_engines, tmp_path):
        pid = api_client.post("/api/projects", json={"name": "p"}).json()["project_id"]
        src = tmp_path / "m.txt"
        src.write_text("宏發精密的報價已收到。", encoding="utf-8")
        with src.open("rb") as fh:
            doc_id = api_client.post(
                f"/api/projects/{pid}/documents", files={"file": ("m.txt", fh, "text/plain")}
            ).json()["doc_id"]
        run_id = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/run").json()["run_id"]
        _wait_run(api_client, run_id)

        review = api_client.post(
            f"/api/projects/{pid}/documents/{doc_id}/manual",
            json={"block_id": "b0", "start": 0, "end": 4, "entity_type": "ORG"},
        ).json()
        # 人工補標後：實體進 mapping，原文中該字串被標記出來
        assert any(e["canonical"] == "宏發精密" for e in review["entries"])
        marked = {s["text"] for b in review["blocks"] for s in b["segments"] if s["entity_id"]}
        assert "宏發精密" in marked

        # 核可後預覽（AI 會看到的內容）不得含真名
        entity_id = next(e["entity_id"] for e in review["entries"] if e["canonical"] == "宏發精密")
        api_client.post(
            f"/api/projects/{pid}/entities/{entity_id}/action?doc_id={doc_id}",
            json={"action": "approve"},
        )
        preview = api_client.get(f"/api/projects/{pid}/documents/{doc_id}/text")
        assert preview.status_code == 200
        assert "宏發精密" not in preview.text

    def test_variant_can_be_added_and_removed(self, api_client, no_engines, tmp_path):
        """自動產生的別名可能掛錯，複核者要能只拿掉那一條，不必拒絕整個實體。"""
        pid = api_client.post("/api/projects", json={"name": "p"}).json()["project_id"]
        src = tmp_path / "v.txt"
        src.write_text("宏發精密的報價已收到，宏發下週回覆。", encoding="utf-8")
        with src.open("rb") as fh:
            doc_id = api_client.post(
                f"/api/projects/{pid}/documents", files={"file": ("v.txt", fh, "text/plain")}
            ).json()["doc_id"]
        run_id = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/run").json()["run_id"]
        _wait_run(api_client, run_id)

        review = api_client.post(
            f"/api/projects/{pid}/documents/{doc_id}/manual",
            json={"block_id": "b0", "start": 0, "end": 4, "entity_type": "ORG"},
        ).json()
        entity_id = next(e["entity_id"] for e in review["entries"] if e["canonical"] == "宏發精密")
        url = f"/api/projects/{pid}/entities/{entity_id}/action?doc_id={doc_id}"

        added = api_client.post(url, json={"action": "add_variant", "value": "宏發"}).json()
        assert "宏發" in next(e for e in added["entries"] if e["entity_id"] == entity_id)["variants"]

        removed = api_client.post(url, json={"action": "remove_variant", "value": "宏發"}).json()
        entry = next(e for e in removed["entries"] if e["entity_id"] == entity_id)
        assert entry["variants"] == []
        assert entry["canonical"] == "宏發精密"  # 只掉別名，實體本身還在

        assert api_client.post(url, json={"action": "remove_variant"}).status_code == 400
        assert (
            api_client.post(url, json={"action": "remove_variant", "value": "不存在"}).status_code
            == 409
        )


class TestI18nAndSettings:
    def test_i18n_langs(self, api_client):
        zh = api_client.get("/api/i18n/zh_TW").json()
        en = api_client.get("/api/i18n/en").json()
        assert set(zh) == set(en)
        assert api_client.get("/api/i18n/fr").status_code == 404

    def test_settings_roundtrip(self, api_client):
        before = api_client.get("/api/settings").json()
        assert before["ner_engine"]
        after = api_client.post("/api/settings", json={"person_prefix": "當事人"}).json()
        assert after["person_prefix"] == "當事人"


class TestWizard:
    def test_wizard_progresses_and_can_skip_llm(self, api_client):
        status = api_client.get("/api/wizard/status").json()
        assert status["state"] == "WELCOME"

        status = api_client.post(
            "/api/wizard/advance", json={"action": "next", "payload": {}}
        ).json()
        assert status["state"] == "SYS_CHECK"
        assert "ram_gb" in status["detail"]

        status = api_client.post(
            "/api/wizard/advance", json={"action": "next", "payload": {}}
        ).json()
        assert status["state"] == "CONSENT"
        assert "components" in status["detail"]

        status = api_client.post(
            "/api/wizard/advance", json={"action": "skip_llm", "payload": {}}
        ).json()
        assert status["state"] == "NER_DOWNLOAD"
        assert status["degraded_llm"] is True

    def test_wizard_state_persists(self, api_client, app_config):
        api_client.post("/api/wizard/advance", json={"action": "next", "payload": {}})
        assert app_config.wizard_state_path.exists()
        reset_machine()
        assert api_client.get("/api/wizard/status").json()["state"] == "SYS_CHECK"


class TestSse:
    def test_events_stream_replays_history(self, api_client, no_engines, tmp_path):
        pid = api_client.post("/api/projects", json={"name": "p"}).json()["project_id"]
        src = tmp_path / "s.txt"
        src.write_text(SAMPLE, encoding="utf-8")
        with src.open("rb") as fh:
            doc_id = api_client.post(
                f"/api/projects/{pid}/documents", files={"file": ("s.txt", fh, "text/plain")}
            ).json()["doc_id"]
        run_id = api_client.post(f"/api/projects/{pid}/documents/{doc_id}/run").json()["run_id"]
        _wait_run(api_client, run_id)

        with api_client.stream("GET", f"/api/runs/{run_id}/events") as res:
            assert res.status_code == 200
            body = "".join(res.iter_text())
        assert "data:" in body
        assert '"done": true' in body or '"done":true' in body


def test_asyncio_available():
    assert asyncio.get_event_loop_policy() is not None

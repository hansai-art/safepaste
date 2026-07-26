"""共用 fixtures：tmp 版 ~/.safepaste、mock 引擎。

高衝突檔：只有各 milestone 指定 owner 可新增 fixture，不得改既有 fixture 簽名。
"""

from __future__ import annotations

import pytest

from safepaste.config import AppConfig, set_config


@pytest.fixture
def app_config(tmp_path):
    """隔離的 ~/.safepaste（tmp_path），並注入為全域設定。"""
    config = AppConfig(home=tmp_path / ".safepaste")
    config.ensure_dirs()
    set_config(config)
    yield config
    set_config(None)  # type: ignore[arg-type]


@pytest.fixture
def api_client(app_config):
    from fastapi.testclient import TestClient

    from safepaste.server.app import create_app

    return TestClient(create_app())

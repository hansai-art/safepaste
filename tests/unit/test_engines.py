"""引擎組裝：模型 tag 比對與降級判斷。"""

from safepaste.server.engines import resolve_model_tag


class TestResolveModelTag:
    def test_exact_match(self):
        assert resolve_model_tag("phi4-mini", ["phi4-mini"]) == "phi4-mini"

    def test_latest_suffix_matches(self):
        """設定寫 phi4-mini，ollama list 回 phi4-mini:latest，不能誤判未安裝。"""
        assert resolve_model_tag("phi4-mini", ["phi4-mini:latest"]) == "phi4-mini:latest"

    def test_explicit_tag_matches_other_tag(self):
        assert resolve_model_tag("gemma4:12b", ["gemma4:latest"]) == "gemma4:latest"

    def test_not_installed(self):
        assert resolve_model_tag("gemma4:12b", ["phi4-mini:latest"]) is None

    def test_empty_list(self):
        assert resolve_model_tag("phi4-mini", []) is None

    def test_prefers_exact_over_prefix(self):
        installed = ["phi4-mini:latest", "phi4-mini"]
        assert resolve_model_tag("phi4-mini", installed) == "phi4-mini"

"""中文簡稱變體自動擴展測試：候選產生（variants.py）+ 文件內過濾與寫入（expand.py）。"""

from safepaste.mapping.expand import expand_variants_in_document
from safepaste.mapping.store import MappingStore
from safepaste.mapping.variants import name_variant_candidates
from safepaste.pipeline.models import DetectionSource, EntityType, TextBlock
from safepaste.sweep.residual import enforce


class TestPersonCandidates:
    def test_full_name_produces_title_given_and_nickname_variants(self):
        cands = name_variant_candidates("林雅婷", EntityType.PERSON)
        for expected in ("林經理", "林總監", "雅婷", "小林", "老林"):
            assert expected in cands

    def test_title_plus_surname_blocked_by_title_suffix_gate(self):
        """「黃主管」本身就是職稱+姓：守門 2 擋下，不產生任何 PERSON 變體
        （這是本次修的核心缺陷：不然會拆出「主管」到處誤配）。"""
        assert name_variant_candidates("黃主管", EntityType.PERSON) == []

    def test_latin_name_splits_on_whitespace(self):
        cands = name_variant_candidates("Amy Lin", EntityType.PERSON)
        assert "Amy" in cands
        assert "Lin" in cands

    def test_non_surname_prefix_produces_nothing(self):
        """「電腦公司」被誤標成 PERSON：首字非已知姓氏，守門 3 擋下。"""
        assert name_variant_candidates("電腦公司", EntityType.PERSON) == []

    def test_other_known_title_suffix_also_blocked(self):
        assert name_variant_candidates("王小姐", EntityType.PERSON) == []

    def test_title_in_the_middle_blocks_the_given_name_candidate(self):
        """「由陳總責成王經理協調」會讓 GLiNER 多吃一個字判出「陳總責」。
        結尾守門接不住職稱夾在中間的情況，拆姓後的「總責」不能當暱稱候選。"""
        cands = name_variant_candidates("陳總責", EntityType.PERSON)
        assert "總責" not in cands
        # 姓氏本身仍然可用：姓+職稱這類候選不受影響，它們不會砍掉姓
        assert "陳經理" in cands
        assert "小陳" in cands


class TestOrgCandidates:
    def test_legal_and_sector_suffix_chain(self):
        cands = name_variant_candidates("昌隆國際企業股份有限公司", EntityType.ORG)
        assert cands == ["昌隆國際企業", "昌隆國際", "昌隆"]


class TestExpandFilters:
    def test_filter_length_rejects_short_candidate(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign(
            "潤科技", EntityType.ORG, DetectionSource.NER, "d1"
        )
        # 剝掉「科技」尾綴只剩「潤」（長度 1），即使原文也有獨立的「潤」字。
        assert name_variant_candidates("潤科技", EntityType.ORG) == ["潤"]
        blocks = [
            TextBlock(
                block_id="b0", text="潤科技今日宣布投資，潤也參與其他計畫。"
            )
        ]
        added = expand_variants_in_document(store, blocks)
        assert "潤" not in added
        assert "潤" not in entry.variants

    def test_filter_not_in_document_text_rejects(self, tmp_path):
        """「林經理」「老林」「小林」這些候選沒被寫進文件裡就不該被加：
        「雅婷」是「林雅婷」的子字串，本來就算「出現在文件裡」，會被加入，
        剛好證明這條過濾只擋「文件裡真的沒有」的候選，不是連子字串都擋。"""
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign(
            "林雅婷", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        blocks = [TextBlock(block_id="b0", text="林雅婷出席會議，會後與同仁討論。")]
        added = expand_variants_in_document(store, blocks)
        assert "林經理" not in added
        assert "老林" not in added
        assert "小林" not in added
        assert "林經理" not in entry.variants
        assert "雅婷" in added

    def test_filter_equals_other_entry_canonical_rejects(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry_other = store.get_or_assign(
            "雅婷", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        entry = store.get_or_assign(
            "林雅婷", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        blocks = [
            TextBlock(
                block_id="b0", text="林雅婷與雅婷出席會議，老林稍後致詞。"
            )
        ]
        added = expand_variants_in_document(store, blocks)
        assert "雅婷" not in added
        assert "雅婷" not in entry.variants
        # 其他候選不該被誤擋
        assert "老林" in added
        assert entry_other.canonical == "雅婷"

    def test_filter_duplicate_of_own_existing_variant_rejects(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign(
            "林雅婷", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        store.add_variant(entry.entity_id, "老林")  # 模擬先前已存在的變體
        blocks = [
            TextBlock(block_id="b0", text="林雅婷與老林、雅婷都出席了。")
        ]
        added = expand_variants_in_document(store, blocks)
        assert "老林" not in added
        assert entry.variants.count("老林") == 1
        assert "雅婷" in added

    def test_filter_collision_between_two_entities_drops_for_both(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        e1 = store.get_or_assign(
            "林雅婷", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        e2 = store.get_or_assign(
            "林建宏", EntityType.PERSON, DetectionSource.NER, "d1"
        )
        text = (
            "林雅婷與林建宏一同出席。老林、小林、林經理稍後致詞，"
            "雅婷與建宏也發言。"
        )
        blocks = [TextBlock(block_id="b0", text=text)]
        added = expand_variants_in_document(store, blocks)
        for shared in ("老林", "小林", "林經理"):
            assert shared not in added
            assert shared not in e1.variants
            assert shared not in e2.variants
        # 各自獨有的候選不受碰撞影響
        assert "雅婷" in added
        assert "建宏" in added

    def test_filter_substring_of_other_active_canonical_rejects(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        store.get_or_assign(
            "昌隆國際科技公司", EntityType.ORG, DetectionSource.NER, "d1"
        )
        entry_short = store.get_or_assign(
            "昌隆企業社", EntityType.ORG, DetectionSource.NER, "d1"
        )
        text = "昌隆國際科技公司與昌隆企業社簽約合作，未來昌隆也將持續投資。"
        blocks = [TextBlock(block_id="b0", text=text)]
        added = expand_variants_in_document(store, blocks)
        assert "昌隆" not in added
        assert "昌隆" not in entry_short.variants


class TestEndToEndWithSweep:
    def test_expanded_variant_is_caught_by_sweep_enforce(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign(
            "林雅婷", EntityType.PERSON, DetectionSource.MANUAL, "d1"
        )
        text = "林雅婷今日出席會議，會後雅婷向媒體致詞，老林也到場關心進度。"
        blocks = [TextBlock(block_id="b0", text=text)]
        added = expand_variants_in_document(store, blocks)
        assert "雅婷" in added
        assert "老林" in added

        new_text, hits = enforce(text, store.active_entries(), block_id="b0")
        assert "林雅婷" not in new_text
        assert "雅婷" not in new_text
        assert "老林" not in new_text
        assert entry.code in new_text
        assert len(hits) >= 1

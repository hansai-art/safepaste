"""全域常數：代碼前綴、預設 port、模型設定。"""

from safepaste.pipeline.models import EntityType

DEFAULT_PORT = 8632

# 代碼前綴（可被 project config 的 code_prefix_overrides 覆蓋）
CODE_PREFIXES: dict[EntityType, str] = {
    EntityType.PERSON: "客戶",
    EntityType.ORG: "公司",
    EntityType.LOCATION: "地點",
    EntityType.TW_NATIONAL_ID: "身分證",
    EntityType.TW_UBN: "統編",
    EntityType.MOBILE_TW: "手機",
    EntityType.LANDLINE_TW: "市話",
    EntityType.EMAIL: "信箱",
    EntityType.CREDIT_CARD: "卡號",
    EntityType.BANK_ACCOUNT: "帳號",
}

# 複核 LLM：依 RAM 推薦（GB 下限, 模型名）由大到小
LLM_MODEL_BY_RAM: list[tuple[int, str]] = [
    (16, "gemma4:12b"),
    (12, "gemma4:e4b"),
    (0, "phi4-mini"),
]

GLINER_MODEL_ID = "onnx-community/gliner_multi-v2.1"
CKIP_MODEL_ID = "ckiplab/bert-base-chinese-ner"

OLLAMA_HOST = "http://127.0.0.1:11434"

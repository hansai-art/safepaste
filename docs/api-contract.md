# API 契約（M0 凍結；schemas 見 src/safepaste/server/schemas.py）

前後端共同契約。改動需 orchestrator 核准並同步兩端 owner。

| Method | Path | Request | Response |
|---|---|---|---|
| GET | /api/health | - | HealthResponse |
| GET | /api/i18n/{lang} | - | dict（i18n 字典，lang: zh_TW / en） |
| GET | /api/projects | - | list[ProjectSummary] |
| POST | /api/projects | CreateProjectRequest | ProjectSummary |
| POST | /api/projects/{pid}/documents | multipart file | UploadResponse |
| POST | /api/projects/{pid}/documents/{doc_id}/run | - | {"run_id": str} |
| GET | /api/runs/{run_id} | - | RunStatusResponse |
| GET | /api/runs/{run_id}/events | - | SSE（StageEvent JSON per event；前端斷線退化 1s polling GET /api/runs/{run_id}） |
| GET | /api/projects/{pid}/documents/{doc_id}/review | - | ReviewData |
| POST | /api/projects/{pid}/entities/{entity_id}/action | EntityActionRequest | ReviewData（重算後全量回傳） |
| POST | /api/projects/{pid}/documents/{doc_id}/manual | ManualDetectionRequest | ReviewData |
| POST | /api/projects/{pid}/documents/{doc_id}/export | - | ExportResponse（pending>0 或 sweep 殘留 → 409） |
| GET | /api/downloads/{token} | - | 檔案下載 |
| POST | /api/restore | RestoreRequest | RestoreResponse |
| GET | /api/wizard/status | - | WizardStatusResponse |
| POST | /api/wizard/advance | WizardAdvanceRequest | WizardStatusResponse |
| GET | /api/settings | - | SettingsResponse |
| POST | /api/settings | SettingsResponse（部分欄位） | SettingsResponse |

前端路由：`#/home` `#/wizard` `#/review/{docId}` `#/export/{docId}` `#/restore` `#/settings`。
Segment.kind 顏色約定：pending 紅、approved 綠、llm_leak 橘、llm_risk 黃底、plain 無色。

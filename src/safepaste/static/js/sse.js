// SSE 封裝：EventSource 監看 pipeline run；error 時自動退化為 1 秒 polling。
// mock 模式：用 timer 模擬 StageEvent 序列。

import { api, isMock } from './api.js';

const TERMINAL_STAGES = new Set(['await_human', 'done', 'error']);

const MOCK_SEQUENCE = [
  { stage: 'parse', progress: 0.12, message: '解析文件結構' },
  { stage: 'detect', progress: 0.3, message: '規則 + NER 偵測中' },
  { stage: 'map', progress: 0.45, message: '建立代碼對照表' },
  { stage: 'replace', progress: 0.6, message: '替換敏感實體' },
  { stage: 'sweep', progress: 0.75, message: '對照表回掃檢查' },
  { stage: 'llm_review', progress: 0.9, message: 'LLM 複核漏網與風險' },
  { stage: 'await_human', progress: 1, message: '等待人工複核' },
];

// handlers: { onEvent(StageEvent), onError(err) }
// 回傳 { close() }。收到 terminal stage 後自動停止。
export function watchRun(runId, handlers = {}) {
  const onEvent = handlers.onEvent || (() => {});
  const onError = handlers.onError || (() => {});
  let closed = false;
  let es = null;
  let pollTimer = null;

  function close() {
    closed = true;
    if (es) {
      es.close();
      es = null;
    }
    if (pollTimer) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function emit(event) {
    if (closed) return;
    onEvent(event);
    if (TERMINAL_STAGES.has(event.stage)) close();
  }

  if (isMock()) {
    let i = 0;
    const timer = window.setInterval(() => {
      if (closed || i >= MOCK_SEQUENCE.length) {
        window.clearInterval(timer);
        return;
      }
      emit(MOCK_SEQUENCE[i]);
      i += 1;
    }, 420);
    return { close };
  }

  function startPolling() {
    if (closed || pollTimer) return;
    pollTimer = window.setInterval(async () => {
      if (closed) return;
      try {
        const status = await api.get(`/api/runs/${runId}`, { silent: true });
        emit({
          stage: status.stage,
          progress: status.progress ?? 0,
          message: status.message || '',
        });
      } catch (err) {
        close();
        onError(err);
      }
    }, 1000);
  }

  try {
    es = new EventSource(`/api/runs/${runId}/events`);
    es.onmessage = (ev) => {
      try {
        emit(JSON.parse(ev.data));
      } catch {
        /* 忽略無法解析的事件 */
      }
    };
    es.onerror = () => {
      if (es) {
        es.close();
        es = null;
      }
      startPolling();
    };
  } catch {
    startPolling();
  }

  return { close };
}

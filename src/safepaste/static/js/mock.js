// ?mock=1 內建假資料：每個 API endpoint 一份合理 mock，供無後端開發與截圖用。
// 狀態存在模組內（可互動：核可 / 拒絕 / 手動補標會更新假資料）。

import { FALLBACK } from './i18n-fallback.js';
import { ApiError } from './api.js';

const DELAY_MS = 120;

function delay(value) {
  return new Promise((resolve) => window.setTimeout(() => resolve(value), DELAY_MS));
}

function hasFlag(name) {
  const search = window.location.search || '';
  const hash = window.location.hash || '';
  const hashQuery = hash.includes('?') ? hash.slice(hash.indexOf('?')) : '';
  const re = new RegExp(`[?&]${name}=1(&|$)`);
  return re.test(search) || re.test(hashQuery);
}

const NOW = '2026-07-27T10:00:00+08:00';

const CODE_PREFIXES = {
  PERSON: '客戶',
  ORG: '公司',
  LOCATION: '地點',
  TW_NATIONAL_ID: '身分證',
  TW_UBN: '統編',
  MOBILE_TW: '手機',
  LANDLINE_TW: '市話',
  EMAIL: '信箱',
  CREDIT_CARD: '卡號',
  BANK_ACCOUNT: '帳號',
};

// ---------- 專案 ----------

const projects = [
  { project_id: 'proj-demo', name: '示範專案', entry_count: 9, document_count: 1 },
];

// ---------- 設定 ----------

const settings = {
  ner_engine: 'gliner',
  llm_model: 'gemma4:12b',
  llm_enabled: true,
  person_prefix: '客戶',
  language: 'zh_TW',
};

// ---------- 複核假資料 ----------

function entry(id, canonical, code, entityType, status, sources, variants = []) {
  return {
    entity_id: id,
    canonical,
    variants,
    code,
    entity_type: entityType,
    sources,
    status,
    documents: ['doc-mock-1'],
    created_at: NOW,
    updated_at: NOW,
  };
}

const review = {
  doc_id: 'doc-mock-1',
  degraded_ner: false,
  degraded_llm: false,
  // e1 的變體「陳經理」偵測層沒抓到，靠第二道防線回掃補上：示範那面警示橫幅
  sweep_fixed: ['陳經理'],
  entries: [
    entry('e1', '陳志明', '客戶A', 'PERSON', 'pending', ['ner'], ['陳經理']),
    entry('e2', '華銘科技股份有限公司', '公司A', 'ORG', 'approved', ['ner', 'sweep'], ['華銘科技']),
    entry('e3', '0912-345-678', '手機A', 'MOBILE_TW', 'approved', ['regex']),
    entry('e4', 'chihming.chen@example.com', '信箱A', 'EMAIL', 'pending', ['regex']),
    entry('e5', '86753090', '統編A', 'TW_UBN', 'pending', ['regex']),
    entry('e6', '013-1234567890123', '帳號A', 'BANK_ACCOUNT', 'pending', ['regex']),
    entry('e7', '林美惠', '客戶B', 'PERSON', 'approved', ['ner']),
    entry('e8', '02-2712-3456', '市話A', 'LANDLINE_TW', 'approved', ['regex']),
    entry('e9', '新竹', '地點A', 'LOCATION', 'pending', ['ner']),
  ],
  blocks: [
    {
      block_id: 'b1',
      segments: [
        { text: '陳志明', entity_id: 'e1', kind: 'pending' },
        { text: '（', entity_id: null, kind: 'plain' },
        { text: '華銘科技股份有限公司', entity_id: 'e2', kind: 'approved' },
        { text: ' 業務經理）於 3 月 12 日來信，希望調整既有合約的付款條件。聯絡方式：', entity_id: null, kind: 'plain' },
        { text: '0912-345-678', entity_id: 'e3', kind: 'approved' },
        { text: '，', entity_id: null, kind: 'plain' },
        { text: 'chihming.chen@example.com', entity_id: 'e4', kind: 'pending' },
        { text: '。', entity_id: null, kind: 'plain' },
      ],
    },
    {
      block_id: 'b2',
      segments: [
        { text: '對方公司統編 ', entity_id: null, kind: 'plain' },
        { text: '86753090', entity_id: 'e5', kind: 'pending' },
        { text: '，合約金額為新台幣 ', entity_id: null, kind: 'plain' },
        { text: '480 萬元', entity_id: null, kind: 'llm_risk' },
        { text: '，指定匯款帳號 ', entity_id: null, kind: 'plain' },
        { text: '013-1234567890123', entity_id: 'e6', kind: 'pending' },
        { text: '。本案由', entity_id: null, kind: 'plain' },
        { text: '林美惠', entity_id: 'e7', kind: 'approved' },
        { text: '協助對接，市話 ', entity_id: null, kind: 'plain' },
        { text: '02-2712-3456', entity_id: 'e8', kind: 'approved' },
        { text: '。', entity_id: null, kind: 'plain' },
      ],
    },
    {
      block_id: 'b3',
      segments: [
        { text: '附件是去年在', entity_id: null, kind: 'plain' },
        { text: '新竹', entity_id: 'e9', kind: 'pending' },
        { text: '辦公室簽署的舊約，乙方代表同樣是', entity_id: null, kind: 'plain' },
        { text: '陳志明', entity_id: 'e1', kind: 'pending' },
        { text: '，內部同事多半叫他', entity_id: null, kind: 'plain' },
        { text: '阿明', entity_id: null, kind: 'llm_leak' },
        { text: '。合約有提到', entity_id: null, kind: 'plain' },
        { text: '竹科第三期新建廠房', entity_id: null, kind: 'llm_risk' },
        { text: '的交機時程，請協助分析新舊付款條件差異，並評估違約風險。', entity_id: null, kind: 'plain' },
      ],
    },
  ],
  llm_leaks: [
    {
      text: '阿明',
      reason: '疑似為「陳志明」的暱稱，規則與 NER 均未偵測到',
      suggested_type: 'PERSON',
      located: true,
    },
    {
      text: 'D 案',
      reason: '內部專案代號，可能間接識別客戶',
      suggested_type: null,
      located: false,
    },
  ],
  llm_risks: [
    {
      clue: '竹科第三期新建廠房',
      inference: '廠址與時程組合後，可能推斷出客戶身分',
      severity: 'high',
    },
    {
      clue: '480 萬元合約金額',
      inference: '金額規模可縮小產業與公司範圍',
      severity: 'medium',
    },
    {
      clue: '3 月 12 日來信',
      inference: '單一時間點不足以識別，風險低',
      severity: 'low',
    },
  ],
};

let manualSeq = 0;

function findEntry(entityId) {
  return review.entries.find((e) => e.entity_id === entityId) || null;
}

function kindForEntry(e) {
  if (e.status === 'approved') return 'approved';
  if (e.status === 'rejected') return 'plain';
  return 'pending';
}

// 依 entries 狀態同步 segment kind 與 pending_count。
function syncReview() {
  for (const block of review.blocks) {
    for (const seg of block.segments) {
      if (seg.entity_id) {
        const e = findEntry(seg.entity_id);
        if (e) seg.kind = kindForEntry(e);
      }
    }
  }
  review.pending_count = review.entries.filter((e) => e.status === 'pending').length;
  return structuredClone(review);
}

syncReview();

function nextCode(entityType) {
  const prefix =
    entityType === 'PERSON' ? settings.person_prefix : CODE_PREFIXES[entityType] || '項目';
  const count = review.entries.filter((e) => e.entity_type === entityType).length;
  return prefix + String.fromCharCode(65 + count);
}

function applyManual(body) {
  const block = review.blocks.find((b) => b.block_id === body.block_id);
  if (!block) throw new ApiError(404, { detail: '找不到 block' });
  const start = body.start;
  const end = body.end;
  const fullText = block.segments.map((s) => s.text).join('');
  const canonical = fullText.slice(start, end).trim();
  if (!canonical) throw new ApiError(400, { detail: '選取範圍是空的' });

  manualSeq += 1;
  const newId = `e-manual-${manualSeq}`;
  const newEntry = entry(newId, canonical, nextCode(body.entity_type), body.entity_type, 'pending', ['manual']);
  review.entries.push(newEntry);

  const out = [];
  let offset = 0;
  for (const seg of block.segments) {
    const segStart = offset;
    const segEnd = offset + seg.text.length;
    offset = segEnd;
    if (segEnd <= start || segStart >= end) {
      out.push(seg);
      continue;
    }
    const beforeLen = Math.max(0, start - segStart);
    const afterStart = Math.min(seg.text.length, Math.max(0, end - segStart));
    if (beforeLen > 0) {
      out.push({ ...seg, text: seg.text.slice(0, beforeLen) });
    }
    out.push({
      text: seg.text.slice(beforeLen, afterStart),
      entity_id: newId,
      kind: 'pending',
    });
    if (afterStart < seg.text.length) {
      out.push({ ...seg, text: seg.text.slice(afterStart) });
    }
  }
  // 合併相鄰的同一新實體片段
  const merged = [];
  for (const seg of out) {
    const prev = merged[merged.length - 1];
    if (prev && prev.entity_id === newId && seg.entity_id === newId) {
      prev.text += seg.text;
    } else {
      merged.push(seg);
    }
  }
  block.segments = merged;
}

function pseudonymizedText() {
  return review.blocks
    .map((b) =>
      b.segments
        .map((seg) => {
          if (seg.entity_id) {
            const e = findEntry(seg.entity_id);
            if (e && e.status === 'approved') return e.code;
          }
          return seg.text;
        })
        .join(''),
    )
    .join('\n\n');
}

// ---------- Wizard ----------

const WIZARD_STATES = [
  'WELCOME',
  'SYSTEM_CHECK',
  'CONSENT',
  'OLLAMA_INSTALL',
  'OLLAMA_START',
  'MODEL_PULL',
  'NER_MODEL',
  'CKIP_OPTIONAL',
  'VERIFY',
  'DONE',
];

const WIZARD_ACTIONS = {
  WELCOME: ['next'],
  SYSTEM_CHECK: ['next'],
  CONSENT: ['consent', 'skip_llm'],
  OLLAMA_INSTALL: ['next', 'skip_llm'],
  OLLAMA_START: ['next'],
  MODEL_PULL: [],
  NER_MODEL: [],
  CKIP_OPTIONAL: ['install_ckip', 'skip'],
  VERIFY: ['next'],
  DONE: [],
};

const WIZARD_MESSAGES = {
  WELCOME: '安心貼會把敏感資料留在你的電腦上。接下來會下載幾個本機元件。',
  SYSTEM_CHECK: '系統檢查通過：記憶體 16 GB、磁碟可用空間 120 GB。',
  CONSENT: '下載前需要你的同意，元件清單如下。',
  OLLAMA_INSTALL: '請依指示安裝 Ollama（本機 LLM 執行環境）。',
  OLLAMA_START: '正在確認 Ollama 服務已啟動。',
  MODEL_PULL: '正在下載 LLM 複核模型 gemma4:12b…',
  NER_MODEL: '正在下載 GLiNER NER 模型…',
  CKIP_OPTIONAL: 'CKIP 對繁體中文人名辨識較佳，屬選配（GPL-3.0 授權，需另行下載）。',
  VERIFY: '驗證通過：偵測 pipeline 與 LLM 複核連線正常。',
  DONE: '安裝完成。',
};

const CONSENT_COMPONENTS = JSON.stringify([
  { name: 'Ollama', size: '約 1.2 GB', license: 'MIT', path: '/Applications/Ollama.app' },
  { name: 'gemma4:12b（LLM 複核模型）', size: '約 8.1 GB', license: 'Gemma License', path: '~/.ollama/models' },
  { name: 'GLiNER multi-v2.1（NER 模型）', size: '約 1.3 GB', license: 'Apache-2.0', path: '~/.safepaste/models' },
]);

// 預設 DONE（讓 mock 直接可看 review 頁）；?wizard=1 時從頭跑精靈。
const wizard = {
  state: hasFlag('wizard') ? 'WELCOME' : 'DONE',
  progress: 0,
  degraded_llm: false,
};

function wizardStatus() {
  // 下載類步驟：每次輪詢自動前進進度
  if (wizard.state === 'MODEL_PULL' || wizard.state === 'NER_MODEL') {
    wizard.progress = Math.min(1, wizard.progress + 0.25);
    if (wizard.progress >= 1) {
      wizard.state = WIZARD_STATES[WIZARD_STATES.indexOf(wizard.state) + 1];
      wizard.progress = 0;
    }
  }
  return {
    state: wizard.state,
    progress: wizard.progress,
    message: WIZARD_MESSAGES[wizard.state] || '',
    actions: WIZARD_ACTIONS[wizard.state] || [],
    degraded_llm: wizard.degraded_llm,
    detail: wizard.state === 'CONSENT' ? { components: CONSENT_COMPONENTS } : {},
  };
}

function wizardAdvance(body) {
  const action = body && body.action;
  const idx = WIZARD_STATES.indexOf(wizard.state);
  if (action === 'skip_llm') {
    wizard.degraded_llm = true;
    wizard.state = 'NER_MODEL';
    wizard.progress = 0;
  } else if (action === 'skip' && wizard.state === 'CKIP_OPTIONAL') {
    wizard.state = 'VERIFY';
  } else if (idx >= 0 && idx < WIZARD_STATES.length - 1) {
    wizard.state = WIZARD_STATES[idx + 1];
    wizard.progress = 0;
  }
  return wizardStatus();
}

// ---------- 還原 ----------

function restoreText(text) {
  const mapping = {};
  for (const e of review.entries) {
    if (e.status !== 'rejected') mapping[e.code] = e.canonical;
  }
  const replacedCounts = {};
  let restored = text;
  for (const [code, canonical] of Object.entries(mapping)) {
    const parts = restored.split(code);
    const count = parts.length - 1;
    if (count > 0) {
      replacedCounts[code] = count;
      restored = parts.join(canonical);
    }
  }
  const prefixes = Object.values(CODE_PREFIXES).concat(['人物', '當事人']);
  const unknown = new Set();
  const re = new RegExp(`(?:${prefixes.join('|')})[A-Z]`, 'g');
  for (const m of restored.matchAll(re)) {
    if (!mapping[m[0]]) unknown.add(m[0]);
  }
  return {
    restored_text: restored,
    replaced_counts: replacedCounts,
    unknown_code_warnings: [...unknown].map((c) => `找不到代碼「${c}」的對照，已保留原樣`),
  };
}

// ---------- 路由 ----------

let projectSeq = 0;
let downloadUrl = null;

export async function mockRequest(method, path, body) {
  const cleanPath = path.split('?')[0];
  const key = `${method} ${cleanPath}`;

  // i18n
  let m = cleanPath.match(/^\/api\/i18n\/(\w+)$/);
  if (method === 'GET' && m) {
    return delay(structuredClone(FALLBACK[m[1]] || FALLBACK.zh_TW));
  }

  if (key === 'GET /api/health') return delay({ status: 'ok', version: 'mock' });

  if (key === 'GET /api/projects') return delay(structuredClone(projects));

  if (key === 'POST /api/projects') {
    projectSeq += 1;
    const p = {
      project_id: `proj-mock-${projectSeq}`,
      name: (body && body.name) || `未命名專案 ${projectSeq}`,
      entry_count: 0,
      document_count: 0,
    };
    projects.push(p);
    return delay(structuredClone(p));
  }

  // 上傳
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/documents$/);
  if (method === 'POST' && m) {
    let filename = 'document.txt';
    if (body instanceof FormData) {
      const f = body.get('file');
      if (f && f.name) filename = f.name;
    }
    const ext = (filename.split('.').pop() || 'txt').toLowerCase();
    const canRoundtrip = ext !== 'pdf';
    return delay({
      doc_id: 'doc-mock-1',
      filename,
      format: ext,
      can_roundtrip: canRoundtrip,
      block_count: 12,
      warnings: canRoundtrip ? [] : ['PDF 僅能匯出文字版：無法保留原始版面'],
    });
  }

  // 啟動 run
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/documents\/([^/]+)\/run$/);
  if (method === 'POST' && m) return delay({ run_id: 'run-mock-1' });

  // run 狀態（polling fallback 用）
  m = cleanPath.match(/^\/api\/runs\/([^/]+)$/);
  if (method === 'GET' && m) {
    return delay({
      run: {
        run_id: m[1],
        project_id: 'proj-demo',
        doc_id: 'doc-mock-1',
        stage: 'await_human',
        degraded_ner: false,
        degraded_llm: false,
        error: null,
        started_at: NOW,
        finished_at: null,
      },
      stage: 'await_human',
      progress: 1,
      message: '等待人工複核',
    });
  }

  // 複核資料
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/documents\/([^/]+)\/review$/);
  if (method === 'GET' && m) {
    const data = syncReview();
    data.doc_id = m[2];
    return delay(data);
  }

  // 實體操作
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/entities\/([^/]+)\/action$/);
  if (method === 'POST' && m) {
    const e = findEntry(m[2]);
    if (!e) throw new ApiError(404, { detail: '找不到實體' });
    const action = body && body.action;
    if (action === 'approve') e.status = 'approved';
    else if (action === 'reject') e.status = 'rejected';
    else if (action === 'override_code' && body.value) e.code = body.value;
    else if (action === 'add_variant' && body.value) e.variants.push(body.value);
    else if (action === 'remove_variant' && body.value)
      e.variants = e.variants.filter((v) => v !== body.value);
    e.updated_at = NOW;
    return delay(syncReview());
  }

  // 手動補標
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/documents\/([^/]+)\/manual$/);
  if (method === 'POST' && m) {
    applyManual(body);
    return delay(syncReview());
  }

  // 匯出
  m = cleanPath.match(/^\/api\/projects\/([^/]+)\/documents\/([^/]+)\/export$/);
  if (method === 'POST' && m) {
    const pending = review.entries.filter((e) => e.status === 'pending').length;
    if (pending > 0) {
      throw new ApiError(409, {
        detail: { message: `還有 ${pending} 項待複核，不能匯出`, pending_count: pending },
      });
    }
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    const blob = new Blob([pseudonymizedText()], { type: 'text/plain;charset=utf-8' });
    downloadUrl = URL.createObjectURL(blob);
    return delay({ download_url: downloadUrl, residual_count: 0 });
  }

  // 還原
  if (key === 'POST /api/restore') {
    return delay(restoreText((body && body.text) || ''));
  }

  // Wizard
  if (key === 'GET /api/wizard/status') return delay(wizardStatus());
  if (key === 'POST /api/wizard/advance') return delay(wizardAdvance(body));

  // 設定
  if (key === 'GET /api/settings') return delay({ ...settings });
  if (key === 'POST /api/settings') {
    Object.assign(settings, body || {});
    return delay({ ...settings });
  }

  throw new ApiError(404, { detail: `mock 未覆蓋的 endpoint：${key}` });
}

// 首次安裝精靈：步驟條 + 目前狀態面板 + advance 按鈕 + 下載進度。

import { api } from '../api.js';
import { t } from '../i18n.js';
import { store, esc } from '../store.js';
import { navigate } from '../app.js';

const STEPS = [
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

// 沒有互動按鈕時輪詢的狀態（下載中）
const POLLING_STATES = new Set(['MODEL_PULL', 'NER_MODEL', 'OLLAMA_START', 'VERIFY']);

let pollTimer = null;

function clearPoll() {
  if (pollTimer) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
}

export async function render(root, params = {}, presetStatus = null) {
  clearPoll();
  const status = presetStatus || (await api.get('/api/wizard/status'));
  store.set({ wizard: status });
  draw(root, status);
}

function consentTable(detail) {
  let components = null;
  if (detail && detail.components) {
    try {
      components = JSON.parse(detail.components);
    } catch {
      components = null;
    }
  }
  let rows = '';
  if (Array.isArray(components)) {
    rows = components
      .map(
        (c) => `
        <tr>
          <td>${esc(c.name || '')}</td>
          <td>${esc(c.size || '')}</td>
          <td>${esc(c.license || '')}</td>
          <td class="mono">${esc(c.path || '')}</td>
        </tr>`,
      )
      .join('');
  } else if (detail && Object.keys(detail).length > 0) {
    rows = Object.entries(detail)
      .map(([k, v]) => `<tr><td>${esc(k)}</td><td colspan="3" class="mono">${esc(v)}</td></tr>`)
      .join('');
  }
  if (!rows) return '';
  return `
    <h3 style="margin-top:18px">${esc(t('wizard.consent.title'))}</h3>
    <table class="consent-table">
      <thead>
        <tr>
          <th>${esc(t('wizard.consent.name'))}</th>
          <th>${esc(t('wizard.consent.size'))}</th>
          <th>${esc(t('wizard.consent.license'))}</th>
          <th>${esc(t('wizard.consent.path'))}</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function draw(root, status) {
  const currentIdx = Math.max(0, STEPS.indexOf(status.state));
  const stepsHtml = STEPS.map((s, i) => {
    const cls = i < currentIdx ? 'done' : i === currentIdx ? 'current' : '';
    const mark = i < currentIdx ? '✓' : String(i + 1);
    return `<li class="${cls}"><span class="step-no">${mark}</span>${esc(t(`wizard.step.${s}`))}</li>`;
  }).join('');

  const showProgress =
    (status.progress > 0 && status.progress < 1) ||
    status.state === 'MODEL_PULL' ||
    status.state === 'NER_MODEL';

  const isDone = status.state === 'DONE';

  root.innerHTML = `
    <h1 class="page-title">${esc(t('wizard.title'))}</h1>
    <p class="page-subtitle">${esc(t('wizard.subtitle'))}</p>
    <div class="wizard-layout">
      <ol class="wizard-steps">${stepsHtml}</ol>
      <div class="card wizard-panel">
        <h3>${esc(t(`wizard.step.${status.state}`))}</h3>
        ${status.degraded_llm ? `<div class="banner warn">${esc(t('wizard.degraded.banner'))}</div>` : ''}
        <p>${esc(isDone ? t('wizard.done.body') : status.message || '')}</p>
        ${
          showProgress
            ? `
          <div class="progress-track"><div class="progress-fill" style="width:${Math.round(
            (status.progress || 0) * 100,
          )}%"></div></div>
          <div class="progress-meta">
            <span>${esc(t('wizard.progress.label'))}</span>
            <span>${Math.round((status.progress || 0) * 100)}%</span>
          </div>`
            : ''
        }
        ${status.state === 'CONSENT' ? consentTable(status.detail) : ''}
        <div class="wizard-actions" id="wizard-actions"></div>
      </div>
    </div>
  `;

  const actionsBox = root.querySelector('#wizard-actions');

  if (isDone) {
    const btn = document.createElement('button');
    btn.className = 'btn primary';
    btn.textContent = t('wizard.done.cta');
    btn.addEventListener('click', () => navigate('#/home'));
    actionsBox.appendChild(btn);
  } else {
    for (const action of status.actions || []) {
      const btn = document.createElement('button');
      const isPrimary = !action.startsWith('skip');
      btn.className = isPrimary ? 'btn primary' : 'btn';
      const label = t(`wizard.action.${action}`);
      btn.textContent = label === `wizard.action.${action}` ? action : label;
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const next = await api.post('/api/wizard/advance', { json: { action } });
          store.set({ wizard: next });
          draw(root, next);
        } finally {
          btn.disabled = false;
        }
      });
      actionsBox.appendChild(btn);
    }
  }

  // 無互動步驟：輪詢刷新（離開 wizard 頁自動停）
  const noActions = !(status.actions && status.actions.length) && !isDone;
  if (noActions && POLLING_STATES.has(status.state)) {
    pollTimer = window.setTimeout(async () => {
      pollTimer = null;
      if (!window.location.hash.startsWith('#/wizard')) return;
      try {
        const next = await api.get('/api/wizard/status', { silent: true });
        store.set({ wizard: next });
        draw(root, next);
      } catch {
        /* 下一輪再試 */
      }
    }, 1200);
  }
}

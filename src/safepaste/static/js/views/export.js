// 匯出頁：複製文字 / 下載檔案 兩個 tab；409（pending 或殘留）時顯示警告。

import { api, resolveProjectId } from '../api.js';
import { t } from '../i18n.js';
import { esc, toast } from '../store.js';
import { navigate } from '../app.js';

export async function render(root, { docId }) {
  const pid = await resolveProjectId();
  root.innerHTML = `
    <h1 class="page-title">${esc(t('export.title'))}</h1>
    <p class="empty-note">${esc(t('export.loading'))}</p>
  `;

  let exportRes;
  try {
    exportRes = await api.post(
      `/api/projects/${encodeURIComponent(pid)}/documents/${encodeURIComponent(docId)}/export`,
      { silent: true },
    );
  } catch (err) {
    if (err && err.status === 409) {
      drawBlocked(root, docId, err);
    } else {
      toast(t('common.error.network'), 'error');
      drawBlocked(root, docId, null);
    }
    return;
  }

  let text = '';
  try {
    const res = await fetch(exportRes.download_url);
    if (res.ok) text = await res.text();
  } catch {
    text = '';
  }
  drawSuccess(root, docId, exportRes, text);
}

function drawBlocked(root, docId, err) {
  let detailMsg = '';
  if (err && err.data && err.data.detail) {
    detailMsg = typeof err.data.detail === 'string' ? err.data.detail : err.data.detail.message || '';
  }
  root.innerHTML = `
    <h1 class="page-title">${esc(t('export.title'))}</h1>
    <div class="banner error">
      <strong>${esc(t('export.blocked.title'))}</strong><br>
      ${esc(detailMsg || t('export.blocked.hint'))}
    </div>
    <button class="btn primary" id="back-review-btn">${esc(t('export.blocked.back'))}</button>
  `;
  root.querySelector('#back-review-btn').addEventListener('click', () => {
    navigate(`#/review/${docId}`);
  });
}

function drawSuccess(root, docId, exportRes, text) {
  const residual = exportRes.residual_count || 0;
  root.innerHTML = `
    <h1 class="page-title">${esc(t('export.title'))}</h1>
    ${residual > 0 ? `<div class="banner warn">${esc(t('export.residualWarning', { n: residual }))}</div>` : ''}
    <div class="tabs">
      <button class="active" data-tab="copy">${esc(t('export.tab.copy'))}</button>
      <button data-tab="download">${esc(t('export.tab.download'))}</button>
    </div>

    <div class="card" data-pane="copy">
      <p class="hint">${esc(t('export.copy.hint'))}</p>
      <textarea class="export-textarea" id="export-text" readonly></textarea>
      <div class="export-actions">
        <button class="btn primary" id="copy-btn">${esc(t('export.copy.button'))}</button>
      </div>
    </div>

    <div class="card" data-pane="download" hidden>
      <p class="hint">${esc(t('export.download.hint'))}</p>
      <div class="export-actions">
        <a class="btn primary" id="download-link" href="${esc(exportRes.download_url)}" download="safepaste-export">
          ${esc(t('export.download.button'))}
        </a>
      </div>
    </div>

    <div class="card">
      <h3>${esc(t('export.next.title'))}</h3>
      <p>${esc(t('export.next.body'))}</p>
      <button class="btn" id="go-restore-btn">${esc(t('export.next.goRestore'))}</button>
    </div>
  `;

  root.querySelector('#export-text').value = text;

  // Tab 切換
  const tabButtons = root.querySelectorAll('.tabs button');
  tabButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      tabButtons.forEach((b) => b.classList.toggle('active', b === btn));
      root.querySelectorAll('[data-pane]').forEach((pane) => {
        pane.hidden = pane.dataset.pane !== btn.dataset.tab;
      });
    });
  });

  root.querySelector('#copy-btn').addEventListener('click', async () => {
    const textarea = root.querySelector('#export-text');
    textarea.select();
    try {
      await navigator.clipboard.writeText(textarea.value);
      toast(t('common.copied'), 'success');
    } catch {
      toast(t('common.copyFailed'), 'error');
    }
  });

  root.querySelector('#go-restore-btn').addEventListener('click', () => navigate('#/restore'));
}

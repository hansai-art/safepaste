// 還原頁：貼 AI 回覆 → 代碼換回原文 + 替換統計 + 未知代碼警告。

import { api, resolveProjectId } from '../api.js';
import { t } from '../i18n.js';
import { store, esc, toast, persistProject } from '../store.js';

export async function render(root) {
  const pid = await resolveProjectId();
  const projects = await api.get('/api/projects', { silent: true }).catch(() => []);

  root.innerHTML = `
    <h1 class="page-title">${esc(t('restore.title'))}</h1>
    <p class="page-subtitle">${esc(t('restore.hint'))}</p>

    <div class="project-row">
      <label for="restore-project">${esc(t('restore.project.label'))}</label>
      <select id="restore-project">
        ${(projects || [])
          .map(
            (p) =>
              `<option value="${esc(p.project_id)}" ${p.project_id === pid ? 'selected' : ''}>${esc(p.name)}</option>`,
          )
          .join('')}
      </select>
    </div>

    <div class="card">
      <textarea id="restore-input" placeholder="${esc(t('restore.placeholder'))}"></textarea>
      <div class="export-actions">
        <button class="btn primary" id="restore-btn">${esc(t('restore.button'))}</button>
      </div>
    </div>

    <div id="restore-result"></div>
  `;

  const select = root.querySelector('#restore-project');
  select.addEventListener('change', () => {
    if (select.value) persistProject(select.value);
  });

  root.querySelector('#restore-btn').addEventListener('click', async () => {
    const text = root.querySelector('#restore-input').value;
    if (!text.trim()) {
      toast(t('restore.empty'), 'error');
      return;
    }
    const projectId = select.value || store.get('currentProjectId');
    let result;
    try {
      result = await api.post('/api/restore', { json: { project_id: projectId, text } });
    } catch {
      return;
    }
    drawResult(root.querySelector('#restore-result'), result);
  });
}

function drawResult(box, result) {
  const counts = Object.entries(result.replaced_counts || {});
  box.innerHTML = `
    <div class="card restore-result">
      <h3>${esc(t('restore.result.title'))}</h3>
      ${(result.unknown_code_warnings || [])
        .map((w) => `<div class="banner warn">${esc(w)}</div>`)
        .join('')}
      <pre id="restored-text">${esc(result.restored_text)}</pre>
      <div class="export-actions">
        <button class="btn primary" id="copy-restored-btn">${esc(t('common.copy'))}</button>
      </div>
    </div>
    <div class="card">
      <h3>${esc(t('restore.stats.title'))}</h3>
      ${
        counts.length
          ? `
        <table class="stats-table">
          <thead>
            <tr><th>${esc(t('restore.stats.code'))}</th><th>${esc(t('restore.stats.count'))}</th></tr>
          </thead>
          <tbody>
            ${counts
              .map(([code, n]) => `<tr><td class="mono">${esc(code)}</td><td>${esc(n)}</td></tr>`)
              .join('')}
          </tbody>
        </table>`
          : `<p class="empty-note">0</p>`
      }
    </div>
  `;

  box.querySelector('#copy-restored-btn').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(result.restored_text);
      toast(t('common.copied'), 'success');
    } catch {
      toast(t('common.copyFailed'), 'error');
    }
  });
}

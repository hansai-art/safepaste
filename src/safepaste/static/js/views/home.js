// 首頁：專案選擇 / 新建 + 拖放上傳 + 上傳摘要 + 假名化進度。

import { api } from '../api.js';
import { t } from '../i18n.js';
import { store, esc, toast, persistProject } from '../store.js';
import { watchRun } from '../sse.js';
import { navigate } from '../app.js';

const ACCEPT_EXTS = ['txt', 'md', 'docx', 'xlsx', 'pdf'];

export async function render(root) {
  root.innerHTML = `
    <div class="home-hero">
      <h1 class="page-title">${esc(t('app.title'))}</h1>
      <p class="page-subtitle">${esc(t('home.subtitle'))}</p>
    </div>

    <div class="project-row">
      <label for="project-select">${esc(t('home.project.label'))}</label>
      <select id="project-select"></select>
      <button class="btn" id="new-project-btn">${esc(t('home.project.new'))}</button>
      <span id="new-project-form" hidden>
        <input type="text" id="new-project-name" placeholder="${esc(t('home.project.namePlaceholder'))}">
        <button class="btn primary" id="create-project-btn">${esc(t('home.project.create'))}</button>
      </span>
    </div>

    <div class="dropzone" id="dropzone" role="button" tabindex="0">
      <div class="dz-title">${esc(t('home.drop.title'))}</div>
      <div class="dz-hint">${esc(t('home.drop.hint'))}</div>
      <input type="file" id="file-input" hidden accept=".txt,.md,.docx,.xlsx,.pdf">
    </div>

    <div id="home-result"></div>
  `;

  const select = root.querySelector('#project-select');
  const resultBox = root.querySelector('#home-result');

  // ---- 專案 ----

  async function loadProjects(selectId) {
    const projects = await api.get('/api/projects', { silent: true }).catch(() => []);
    select.innerHTML = '';
    if (!Array.isArray(projects) || projects.length === 0) {
      const opt = document.createElement('option');
      opt.value = '';
      opt.textContent = t('home.project.empty');
      select.appendChild(opt);
      return;
    }
    for (const p of projects) {
      const opt = document.createElement('option');
      opt.value = p.project_id;
      opt.textContent = p.name;
      select.appendChild(opt);
    }
    const wanted = selectId || store.get('currentProjectId');
    if (wanted && projects.some((p) => p.project_id === wanted)) {
      select.value = wanted;
    }
    persistProject(select.value);
  }

  select.addEventListener('change', () => {
    if (select.value) persistProject(select.value);
  });

  root.querySelector('#new-project-btn').addEventListener('click', () => {
    const form = root.querySelector('#new-project-form');
    form.hidden = !form.hidden;
    if (!form.hidden) root.querySelector('#new-project-name').focus();
  });

  root.querySelector('#create-project-btn').addEventListener('click', async () => {
    const input = root.querySelector('#new-project-name');
    const name = input.value.trim();
    if (!name) {
      input.focus();
      return;
    }
    const created = await api.post('/api/projects', { json: { name } });
    toast(t('home.project.created'), 'success');
    input.value = '';
    root.querySelector('#new-project-form').hidden = true;
    await loadProjects(created.project_id);
  });

  await loadProjects();

  // ---- 上傳 ----

  const dropzone = root.querySelector('#dropzone');
  const fileInput = root.querySelector('#file-input');

  dropzone.addEventListener('click', () => fileInput.click());
  dropzone.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' || ev.key === ' ') fileInput.click();
  });
  dropzone.addEventListener('dragover', (ev) => {
    ev.preventDefault();
    dropzone.classList.add('dragover');
  });
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragover'));
  dropzone.addEventListener('drop', (ev) => {
    ev.preventDefault();
    dropzone.classList.remove('dragover');
    const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
    if (file) handleFile(file);
  });
  fileInput.addEventListener('change', () => {
    if (fileInput.files && fileInput.files[0]) handleFile(fileInput.files[0]);
    fileInput.value = '';
  });

  async function handleFile(file) {
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    if (!ACCEPT_EXTS.includes(ext)) {
      toast(t('home.drop.reject', { name: file.name }), 'error');
      return;
    }
    const pid = select.value;
    if (!pid) {
      toast(t('home.project.empty'), 'error');
      return;
    }
    resultBox.innerHTML = `<div class="card"><p class="empty-note">${esc(t('home.upload.uploading'))}</p></div>`;
    const formData = new FormData();
    formData.append('file', file);
    let upload;
    try {
      upload = await api.post(`/api/projects/${encodeURIComponent(pid)}/documents`, { formData });
    } catch {
      resultBox.innerHTML = '';
      return;
    }
    store.set({ lastUpload: upload });
    renderUploadSummary(pid, upload);
  }

  function renderUploadSummary(pid, upload) {
    const warnings = [];
    if (!upload.can_roundtrip) {
      warnings.push(t('home.upload.pdfWarning'));
    }
    for (const w of upload.warnings || []) {
      if (!warnings.includes(w)) warnings.push(w);
    }
    resultBox.innerHTML = `
      <div class="card upload-summary">
        <h3>${esc(t('home.upload.title'))}</h3>
        ${warnings.map((w) => `<div class="banner warn">${esc(w)}</div>`).join('')}
        <dl>
          <dt>${esc(t('home.upload.filename'))}</dt><dd>${esc(upload.filename)}</dd>
          <dt>${esc(t('home.upload.format'))}</dt><dd>${esc(upload.format)}</dd>
          <dt>${esc(t('home.upload.blocks'))}</dt><dd>${esc(upload.block_count)}</dd>
          <dt>${esc(t('home.upload.roundtrip'))}</dt>
          <dd>${esc(t(upload.can_roundtrip ? 'home.upload.roundtrip.yes' : 'home.upload.roundtrip.no'))}</dd>
        </dl>
        <button class="btn primary" id="start-run-btn">${esc(t('home.upload.start'))}</button>
      </div>
    `;
    resultBox.querySelector('#start-run-btn').addEventListener('click', () => startRun(pid, upload));
  }

  async function startRun(pid, upload) {
    let runRes;
    try {
      runRes = await api.post(
        `/api/projects/${encodeURIComponent(pid)}/documents/${encodeURIComponent(upload.doc_id)}/run`,
        {},
      );
    } catch {
      return;
    }
    resultBox.innerHTML = `
      <div class="card">
        <h3>${esc(t('home.progress.title'))}</h3>
        <div class="progress-track"><div class="progress-fill" id="run-fill"></div></div>
        <div class="progress-meta">
          <span id="run-stage"></span>
          <span id="run-message"></span>
        </div>
      </div>
    `;
    const fill = resultBox.querySelector('#run-fill');
    const stageEl = resultBox.querySelector('#run-stage');
    const messageEl = resultBox.querySelector('#run-message');

    watchRun(runRes.run_id, {
      onEvent: (event) => {
        fill.style.width = `${Math.round((event.progress || 0) * 100)}%`;
        stageEl.textContent = t(`stage.${event.stage}`);
        messageEl.textContent = event.message || '';
        if (event.stage === 'await_human' || event.stage === 'done') {
          navigate(`#/review/${upload.doc_id}`);
        } else if (event.stage === 'error') {
          toast(t('home.progress.error', { msg: event.message || 'unknown' }), 'error');
        }
      },
      onError: () => {
        toast(t('common.error.network'), 'error');
      },
    });
  }
}

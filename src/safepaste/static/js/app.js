// 入口：hash router + 頁殼（導覽列、四道防線狀態、mock banner、toast root）。

import { initI18n, t, applyI18n } from './i18n.js';
import { api, isMock } from './api.js';
import { store, esc, loadPersistedProject } from './store.js';
import * as homeView from './views/home.js';
import * as wizardView from './views/wizard.js';
import * as reviewView from './views/review.js';
import * as exportView from './views/export.js';
import * as restoreView from './views/restore.js';
import * as settingsView from './views/settings.js';

const ROUTES = [
  { pattern: /^#\/home$/, view: homeView, nav: '#/home' },
  { pattern: /^#\/wizard$/, view: wizardView, nav: null },
  { pattern: /^#\/review\/([^/?#]+)$/, view: reviewView, params: ['docId'], nav: null },
  { pattern: /^#\/export\/([^/?#]+)$/, view: exportView, params: ['docId'], nav: null },
  { pattern: /^#\/restore$/, view: restoreView, nav: '#/restore' },
  { pattern: /^#\/settings$/, view: settingsView, nav: '#/settings' },
];

function currentHashPath() {
  const hash = window.location.hash || '#/home';
  return hash.split('?')[0];
}

function currentHashQuery() {
  const hash = window.location.hash || '';
  return hash.includes('?') ? hash.slice(hash.indexOf('?')) : '';
}

// 保留 mock query，讓 mock 模式下站內跳轉不掉旗標。
export function navigate(path) {
  const query = currentHashQuery();
  window.location.hash = path + query;
}

// ---------- 頁殼 ----------

function defenseDots() {
  const wizard = store.get('wizard');
  const reviewData = store.get('lastReview');
  const ready = wizard && wizard.state === 'DONE';
  const degradedLlm =
    (wizard && wizard.degraded_llm) || (reviewData && reviewData.degraded_llm) || false;
  const degradedNer = (reviewData && reviewData.degraded_ner) || false;
  const dots = [
    { key: 'nav.defense.d1', on: Boolean(ready && !degradedNer) },
    { key: 'nav.defense.d2', on: Boolean(ready) },
    { key: 'nav.defense.d3', on: Boolean(ready && !degradedLlm) },
    { key: 'nav.defense.d4', on: Boolean(ready) },
  ];
  return dots
    .map(
      (d) =>
        `<span class="defense-dot ${d.on ? 'on' : ''}" title="${esc(
          `${t(d.key)}：${t(d.on ? 'nav.defense.on' : 'nav.defense.off')}`,
        )}"></span>`,
    )
    .join('');
}

function renderShell() {
  const topbar = document.getElementById('topbar');
  topbar.className = 'topbar';
  topbar.innerHTML = `
    <a class="brand" href="#/home">${esc(t('app.title'))}</a>
    <nav>
      <a href="#/home" data-nav="#/home">${esc(t('nav.home'))}</a>
      <a href="#/restore" data-nav="#/restore">${esc(t('nav.restore'))}</a>
      <a href="#/settings" data-nav="#/settings">${esc(t('nav.settings'))}</a>
    </nav>
    <div class="defense-status" title="${esc(t('nav.defense.title'))}">
      <span class="defense-label">${esc(t('nav.defense.title'))}</span>
      <span id="defense-dots">${defenseDots()}</span>
    </div>
  `;
  // 站內連結保留 mock query
  topbar.querySelectorAll('a[href^="#/"]').forEach((a) => {
    a.addEventListener('click', (ev) => {
      ev.preventDefault();
      navigate(a.getAttribute('href'));
    });
  });

  const mockBanner = document.getElementById('mock-banner');
  if (isMock()) {
    mockBanner.hidden = false;
    mockBanner.className = 'mock-banner';
    mockBanner.textContent = t('mock.banner');
  } else {
    mockBanner.hidden = true;
  }
  updateActiveNav();
}

function updateActiveNav() {
  const path = currentHashPath();
  document.querySelectorAll('.topbar nav a').forEach((a) => {
    a.classList.toggle('active', a.dataset.nav === path);
  });
}

function updateDefenseDots() {
  const el = document.getElementById('defense-dots');
  if (el) el.innerHTML = defenseDots();
}

// ---------- Router ----------

let routing = false;

async function route() {
  if (routing) return;
  routing = true;
  try {
    const path = currentHashPath();
    let matched = null;
    let params = {};
    for (const r of ROUTES) {
      const m = path.match(r.pattern);
      if (m) {
        matched = r;
        (r.params || []).forEach((name, i) => {
          params[name] = decodeURIComponent(m[i + 1]);
        });
        break;
      }
    }
    if (!matched) {
      navigate('#/home');
      return;
    }
    updateActiveNav();
    const main = document.getElementById('view');
    main.innerHTML = `<p class="empty-note">${esc(t('app.loading'))}</p>`;
    try {
      await matched.view.render(main, params);
      applyI18n(main);
    } catch (err) {
      console.error('view render failed', err);
      main.innerHTML = `<div class="banner error">${esc(t('app.routeError'))}</div>`;
    }
    window.scrollTo(0, 0);
  } finally {
    routing = false;
  }
}

// ---------- 啟動 ----------

let lastLang = null;

async function boot() {
  await initI18n();
  lastLang = store.get('lang');
  store.state.currentProjectId = loadPersistedProject();
  renderShell();

  // 首次安裝檢查：state 非 DONE 先導到精靈
  try {
    const status = await api.get('/api/wizard/status', { silent: true });
    store.set({ wizard: status });
    if (status && status.state !== 'DONE' && currentHashPath() !== '#/wizard') {
      navigate('#/wizard');
    }
  } catch {
    // 後端尚未就緒：不擋前端開發
  }

  store.subscribe((state) => {
    if (state.lang !== lastLang) {
      lastLang = state.lang;
      renderShell();
      route();
      return;
    }
    updateDefenseDots();
  });

  window.addEventListener('hashchange', () => {
    renderShell(); // mock banner / active nav 可能隨 hash query 改變
    route();
  });

  await route();
}

boot();

// 全域輕量 state + pub/sub + 共用 UI 小工具（toast / escapeHtml）。

export const store = {
  state: {
    lang: 'zh_TW',
    currentProjectId: null,
    wizard: null, // WizardStatusResponse
    lastUpload: null, // UploadResponse
    lastReview: null, // ReviewData（供防線圖示參考 degraded 狀態）
  },
  listeners: new Set(),

  get(key) {
    return this.state[key];
  },

  set(patch) {
    Object.assign(this.state, patch);
    this.emit();
  },

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  },

  emit() {
    for (const fn of this.listeners) {
      try {
        fn(this.state);
      } catch (err) {
        console.warn('store listener error', err);
      }
    }
  },
};

const PROJECT_KEY = 'safepaste.currentProjectId';

export function loadPersistedProject() {
  try {
    return window.localStorage.getItem(PROJECT_KEY) || null;
  } catch {
    return null;
  }
}

export function persistProject(pid) {
  store.set({ currentProjectId: pid });
  try {
    if (pid) window.localStorage.setItem(PROJECT_KEY, pid);
  } catch {
    /* localStorage 不可用時忽略 */
  }
}

export function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function toast(message, kind = 'info') {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.textContent = message;
  root.appendChild(el);
  window.setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.3s ease';
    window.setTimeout(() => el.remove(), 320);
  }, 3200);
}

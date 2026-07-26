// i18n：啟動抓 /api/i18n/{lang}；失敗時用內嵌 fallback（i18n-fallback.js，由 JSON 正本產生）。

import { FALLBACK } from './i18n-fallback.js';
import { api } from './api.js';
import { store } from './store.js';

const LANG_KEY = 'safepaste.lang';
const SUPPORTED = ['zh_TW', 'en'];

let currentLang = 'zh_TW';
let dict = FALLBACK.zh_TW;

export function getLang() {
  return currentLang;
}

async function loadDict() {
  let loaded = null;
  try {
    loaded = await api.get(`/api/i18n/${currentLang}`, { silent: true });
  } catch {
    loaded = null;
  }
  if (loaded && typeof loaded === 'object' && Object.keys(loaded).length > 0) {
    dict = loaded;
  } else {
    dict = FALLBACK[currentLang] || FALLBACK.zh_TW;
  }
}

export async function initI18n() {
  let saved = null;
  try {
    saved = window.localStorage.getItem(LANG_KEY);
  } catch {
    saved = null;
  }
  currentLang = SUPPORTED.includes(saved) ? saved : 'zh_TW';
  store.state.lang = currentLang;
  await loadDict();
}

export async function setLang(lang) {
  if (!SUPPORTED.includes(lang) || lang === currentLang) return;
  currentLang = lang;
  try {
    window.localStorage.setItem(LANG_KEY, lang);
  } catch {
    /* ignore */
  }
  await loadDict();
  store.set({ lang });
}

export function t(key, params) {
  let text = dict[key];
  if (text === undefined) text = FALLBACK.zh_TW[key];
  if (text === undefined) text = key;
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      text = text.replaceAll(`{${k}}`, String(v));
    }
  }
  return text;
}

// 掃描 data-i18n / data-i18n-placeholder / data-i18n-title 屬性。
export function applyI18n(root = document) {
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder));
  });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => {
    el.setAttribute('title', t(el.dataset.i18nTitle));
  });
}

// fetch 封裝：JSON 處理、錯誤統一 toast、?mock=1 時走內建假資料。

import { toast, store, persistProject } from './store.js';
import { t } from './i18n.js';
import { mockRequest } from './mock.js';

export class ApiError extends Error {
  constructor(status, data, message) {
    super(message || `HTTP ${status}`);
    this.status = status;
    this.data = data;
  }
}

// mock 旗標同時看 location.search 與 hash 內的 query（#/review/x?mock=1）。
export function isMock() {
  const search = window.location.search || '';
  const hash = window.location.hash || '';
  const hashQuery = hash.includes('?') ? hash.slice(hash.indexOf('?')) : '';
  return /[?&]mock=1(&|$)/.test(search) || /[?&]mock=1(&|$)/.test(hashQuery);
}

function extractDetailMessage(data) {
  if (!data) return '';
  if (typeof data.detail === 'string') return data.detail;
  if (data.detail && typeof data.detail === 'object') {
    return data.detail.message || JSON.stringify(data.detail);
  }
  if (typeof data.message === 'string') return data.message;
  return '';
}

async function request(method, path, options = {}) {
  const { json, formData, silent = false } = options;

  if (isMock()) {
    try {
      return await mockRequest(method, path, json ?? formData ?? null);
    } catch (err) {
      if (!silent) {
        const msg =
          err instanceof ApiError
            ? extractDetailMessage(err.data) || t('common.error.http', { status: err.status })
            : t('common.error.generic', { msg: String(err && err.message ? err.message : err) });
        toast(msg, 'error');
      }
      throw err;
    }
  }

  let res;
  try {
    res = await fetch(path, {
      method,
      headers: json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: json !== undefined ? JSON.stringify(json) : formData,
    });
  } catch (err) {
    if (!silent) toast(t('common.error.network'), 'error');
    throw new ApiError(0, null, String(err));
  }

  if (!res.ok) {
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    const detail = extractDetailMessage(data);
    const error = new ApiError(res.status, data, detail || `HTTP ${res.status}`);
    if (!silent) {
      toast(detail || t('common.error.http', { status: res.status }), 'error');
    }
    throw error;
  }

  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) return res.json();
  return res.text();
}

export const api = {
  get: (path, options) => request('GET', path, options),
  post: (path, options) => request('POST', path, options),
};

// 取得目前專案 id：store 有就用，沒有就抓第一個專案。
export async function resolveProjectId() {
  const existing = store.get('currentProjectId');
  if (existing) return existing;
  const projects = await api.get('/api/projects', { silent: true }).catch(() => []);
  if (Array.isArray(projects) && projects.length > 0) {
    persistProject(projects[0].project_id);
    return projects[0].project_id;
  }
  return null;
}

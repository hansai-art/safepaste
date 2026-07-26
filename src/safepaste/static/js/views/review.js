// 複核頁（產品核心）：左欄 segments 上色、右欄實體 / 漏網 / 風險三清單、
// 手動補標（滑選文字）、底部固定確認 bar。

import { api, resolveProjectId } from '../api.js';
import { t } from '../i18n.js';
import { store, esc } from '../store.js';
import { navigate } from '../app.js';

const ENTITY_TYPES = [
  'PERSON',
  'ORG',
  'LOCATION',
  'TW_NATIONAL_ID',
  'TW_UBN',
  'MOBILE_TW',
  'LANDLINE_TW',
  'EMAIL',
  'CREDIT_CARD',
  'BANK_ACCOUNT',
];

const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };

export async function render(root, { docId }) {
  const pid = await resolveProjectId();
  const data = await api.get(
    `/api/projects/${encodeURIComponent(pid)}/documents/${encodeURIComponent(docId)}/review`,
  );
  draw(root, pid, docId, data);
}

function sourceBadges(sources) {
  return (sources || [])
    .map((s) => `<span class="badge src-${esc(s)}">${esc(t(`source.${s}`))}</span>`)
    .join('');
}

function entityRow(e) {
  const disabledApprove = e.status === 'approved' ? 'disabled' : '';
  const disabledReject = e.status === 'rejected' ? 'disabled' : '';
  return `
    <div class="entity-row st-${esc(e.status)}" data-eid="${esc(e.entity_id)}">
      <div class="entity-main">
        <span class="entity-orig">${esc(e.canonical)}</span>
        <span class="entity-arrow">→</span>
        <span class="entity-code">${esc(e.code)}</span>
        ${sourceBadges(e.sources)}
        <span class="badge">${esc(t(`review.entities.status.${e.status}`))}</span>
      </div>
      ${
        e.variants && e.variants.length
          ? `<div class="entity-variants">${esc(t('review.entities.variants'))}：${e.variants
              .map(
                (v) =>
                  `<span class="variant-chip">${esc(v)}<button class="variant-drop" data-action="remove_variant" data-variant="${esc(
                    v,
                  )}" title="${esc(t('review.entities.removeVariant'))}" aria-label="${esc(
                    t('review.entities.removeVariant'),
                  )}：${esc(v)}">×</button></span>`,
              )
              .join('')}</div>`
          : ''
      }
      <div class="entity-actions">
        <button class="btn small" data-action="approve" ${disabledApprove}>${esc(t('review.entities.approve'))}</button>
        <button class="btn small danger" data-action="reject" ${disabledReject}>${esc(t('review.entities.reject'))}</button>
        <button class="btn small" data-action="override_code">${esc(t('review.entities.overrideCode'))}</button>
        <button class="btn small" data-action="add_variant">${esc(t('review.entities.addVariant'))}</button>
      </div>
    </div>
  `;
}

function entitiesHtml(entries) {
  if (!entries.length) return `<p class="empty-note">${esc(t('review.entities.empty'))}</p>`;
  const groups = new Map();
  for (const e of entries) {
    if (!groups.has(e.entity_type)) groups.set(e.entity_type, []);
    groups.get(e.entity_type).push(e);
  }
  let html = '';
  for (const [type, list] of groups) {
    html += `<div class="entity-group-title">${esc(t(`type.${type}`))}（${list.length}）</div>`;
    html += list.map(entityRow).join('');
  }
  return html;
}

function leaksHtml(leaks) {
  if (!leaks.length) return `<p class="empty-note">${esc(t('review.leaks.empty'))}</p>`;
  return leaks
    .map(
      (leak) => `
      <div class="leak-item">
        <div class="leak-text">${esc(leak.text)}
          ${leak.located === false ? `<span class="badge">${esc(t('review.leaks.unlocated'))}</span>` : ''}
          ${
            leak.suggested_type
              ? `<span class="badge">${esc(t('review.leaks.suggested'))}：${esc(
                  t(`type.${leak.suggested_type}`),
                )}</span>`
              : ''
          }
        </div>
        <div class="leak-reason">${esc(leak.reason)}</div>
      </div>`,
    )
    .join('');
}

function risksHtml(risks) {
  if (!risks.length) return `<p class="empty-note">${esc(t('review.risks.empty'))}</p>`;
  const sorted = [...risks].sort(
    (a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9),
  );
  return sorted
    .map(
      (r) => `
      <div class="risk-item">
        <div class="risk-clue">
          <span class="sev-dot sev-${esc(r.severity)}"></span>
          ${esc(r.clue)}
          <span class="badge">${esc(t(`review.risks.severity.${r.severity}`))}</span>
        </div>
        <div class="risk-inference">${esc(r.inference)}</div>
      </div>`,
    )
    .join('');
}

function blocksHtml(blocks) {
  return blocks
    .map(
      (b) => `
      <div class="rv-block" data-block-id="${esc(b.block_id)}">${b.segments
        .map((seg) => {
          const cls = seg.kind === 'plain' ? '' : ` seg-${esc(seg.kind)}`;
          const clickable = seg.entity_id || seg.kind === 'llm_leak' || seg.kind === 'llm_risk';
          return `<span class="seg${cls}${clickable ? ' clickable' : ''}"${
            seg.entity_id ? ` data-eid="${esc(seg.entity_id)}"` : ''
          } data-kind="${esc(seg.kind)}">${esc(seg.text)}</span>`;
        })
        .join('')}</div>`,
    )
    .join('');
}

function draw(root, pid, docId, data) {
  store.set({ lastReview: data });
  const pending = data.pending_count || 0;

  root.innerHTML = `
    <h1 class="page-title">${esc(t('review.title'))}</h1>
    ${data.degraded_ner ? `<div class="banner warn">${esc(t('review.banner.degradedNer'))}</div>` : ''}
    ${data.degraded_llm ? `<div class="banner warn">${esc(t('review.banner.degradedLlm'))}</div>` : ''}
    ${
      (data.sweep_fixed || []).length
        ? `<div class="banner warn">${esc(
            t('review.banner.sweepFixed', { count: data.sweep_fixed.length })
          )}<br><code>${data.sweep_fixed.map(esc).join('、')}</code></div>`
        : ''
    }
    <div class="review-layout">
      <div class="review-doc">
        <div class="legend">
          <span class="chip seg-pending">${esc(t('review.legend.pending'))}</span>
          <span class="chip seg-approved">${esc(t('review.legend.approved'))}</span>
          <span class="chip seg-llm_leak">${esc(t('review.legend.llm_leak'))}</span>
          <span class="chip seg-llm_risk">${esc(t('review.legend.llm_risk'))}</span>
          <span>${esc(t('review.manual.hint'))}</span>
        </div>
        <div id="review-blocks">${blocksHtml(data.blocks)}</div>
      </div>
      <div class="review-side">
        <div class="side-card">
          <header>
            <h3>${esc(t('review.entities.title'))} <span class="count-chip">${data.entries.length}</span></h3>
            <button class="btn small primary" id="approve-all-btn">${esc(t('review.entities.approveAll'))}</button>
          </header>
          <div class="side-body" id="entities-box">${entitiesHtml(data.entries)}</div>
        </div>
        <div class="side-card">
          <header><h3>${esc(t('review.leaks.title'))} <span class="count-chip">${data.llm_leaks.length}</span></h3></header>
          <div class="side-body" id="leaks-box">${leaksHtml(data.llm_leaks)}</div>
        </div>
        <div class="side-card">
          <header><h3>${esc(t('review.risks.title'))} <span class="count-chip">${data.llm_risks.length}</span></h3></header>
          <div class="side-body" id="risks-box">${risksHtml(data.llm_risks)}</div>
        </div>
      </div>
    </div>
    <div class="review-footer">
      <span class="pending-note ${pending === 0 ? 'ok' : ''}">
        ${esc(pending > 0 ? t('review.footer.pending', { n: pending }) : t('review.footer.allDone'))}
      </span>
      <button class="btn primary" id="go-export-btn" ${pending > 0 ? 'disabled' : ''}>
        ${esc(t('review.footer.export'))}
      </button>
    </div>
  `;

  wireEvents(root, pid, docId, data);
}

async function entityAction(root, pid, docId, entityId, action, value) {
  const data = await api.post(
    `/api/projects/${encodeURIComponent(pid)}/entities/${encodeURIComponent(entityId)}/action`,
    { json: { action, value: value ?? null } },
  );
  draw(root, pid, docId, data);
}

function wireEvents(root, pid, docId, data) {
  // 右欄實體操作
  root.querySelector('#entities-box').addEventListener('click', async (ev) => {
    const btn = ev.target.closest('button[data-action]');
    if (!btn) return;
    const row = btn.closest('.entity-row');
    const entityId = row.dataset.eid;
    const action = btn.dataset.action;
    if (action === 'remove_variant') {
      // 自動產生的別名可能掛錯，直接拿掉那一條，不必為此拒絕整個實體
      await entityAction(root, pid, docId, entityId, action, btn.dataset.variant);
      return;
    }
    if (action === 'override_code' || action === 'add_variant') {
      const promptKey =
        action === 'override_code' ? 'review.entities.overridePrompt' : 'review.entities.variantPrompt';
      const value = await promptModal(t(promptKey));
      if (!value) return;
      await entityAction(root, pid, docId, entityId, action, value);
      return;
    }
    await entityAction(root, pid, docId, entityId, action);
  });

  // 全部核可：逐一 approve pending 實體
  root.querySelector('#approve-all-btn').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    const pendingEntries = data.entries.filter((e) => e.status === 'pending');
    if (!pendingEntries.length) return;
    btn.disabled = true;
    let latest = null;
    try {
      for (const e of pendingEntries) {
        latest = await api.post(
          `/api/projects/${encodeURIComponent(pid)}/entities/${encodeURIComponent(e.entity_id)}/action`,
          { json: { action: 'approve', value: null } },
        );
      }
    } finally {
      if (latest) draw(root, pid, docId, latest);
      else btn.disabled = false;
    }
  });

  // 左欄 segment 點擊 → 高亮右欄對應項
  root.querySelector('#review-blocks').addEventListener('click', (ev) => {
    const seg = ev.target.closest('.seg.clickable');
    if (!seg) return;
    if (seg.dataset.eid) {
      const row = root.querySelector(`.entity-row[data-eid="${CSS.escape(seg.dataset.eid)}"]`);
      if (row) flashRow(row);
    } else if (seg.dataset.kind === 'llm_leak') {
      root.querySelector('#leaks-box').scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else if (seg.dataset.kind === 'llm_risk') {
      root.querySelector('#risks-box').scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  });

  // 底部匯出
  root.querySelector('#go-export-btn').addEventListener('click', () => {
    navigate(`#/export/${docId}`);
  });

  // 手動補標
  wireManualTagging(root, pid, docId);
}

function flashRow(row) {
  row.scrollIntoView({ behavior: 'smooth', block: 'center' });
  row.classList.add('flash');
  window.setTimeout(() => row.classList.remove('flash'), 1600);
}

// ---------- 手動補標 ----------

function wireManualTagging(root, pid, docId) {
  const blocksBox = root.querySelector('#review-blocks');

  function removeMenu() {
    document.querySelectorAll('.manual-menu').forEach((el) => el.remove());
  }

  blocksBox.addEventListener('mouseup', () => {
    removeMenu();
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
    const range = selection.getRangeAt(0);
    const anchorNode = range.commonAncestorContainer;
    const anchorEl = anchorNode.nodeType === 1 ? anchorNode : anchorNode.parentElement;
    const blockEl = anchorEl ? anchorEl.closest('.rv-block') : null;
    if (!blockEl || !blocksBox.contains(blockEl)) return;

    // 選取範圍必須完整落在同一個 block
    if (!blockEl.contains(range.startContainer) || !blockEl.contains(range.endContainer)) return;

    // 計算 block 內字元偏移（半開區間 [start, end)）
    const pre = document.createRange();
    pre.selectNodeContents(blockEl);
    pre.setEnd(range.startContainer, range.startOffset);
    const start = pre.toString().length;
    const selectedText = range.toString();
    const end = start + selectedText.length;
    if (end <= start) return;

    showManualMenu(range, blockEl.dataset.blockId, start, end);
  });

  document.addEventListener('mousedown', (ev) => {
    if (!ev.target.closest('.manual-menu')) removeMenu();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') removeMenu();
  });

  function showManualMenu(range, blockId, start, end) {
    const rect = range.getBoundingClientRect();
    const menu = document.createElement('div');
    menu.className = 'manual-menu';
    menu.innerHTML = `
      <div class="mm-title">${esc(t('review.manual.title'))}</div>
      <div class="mm-grid">
        ${ENTITY_TYPES.map(
          (type) => `<button class="btn small" data-type="${type}">${esc(t(`type.${type}`))}</button>`,
        ).join('')}
      </div>
    `;
    menu.style.left = `${Math.max(8, rect.left + window.scrollX)}px`;
    menu.style.top = `${rect.bottom + window.scrollY + 6}px`;
    document.body.appendChild(menu);

    menu.addEventListener('click', async (ev) => {
      const btn = ev.target.closest('button[data-type]');
      if (!btn) return;
      const entityType = btn.dataset.type;
      removeMenu();
      window.getSelection().removeAllRanges();
      try {
        const data = await api.post(
          `/api/projects/${encodeURIComponent(pid)}/documents/${encodeURIComponent(docId)}/manual`,
          { json: { block_id: blockId, start, end, entity_type: entityType } },
        );
        draw(root, pid, docId, data);
      } catch {
        /* toast 已由 api.js 顯示 */
      }
    });
  }
}

// ---------- 小型 prompt modal ----------

function promptModal(title) {
  return new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.innerHTML = `
      <div class="modal-box">
        <h4>${esc(title)}</h4>
        <input type="text" id="modal-input">
        <div class="modal-actions">
          <button class="btn" id="modal-cancel">${esc(t('common.cancel'))}</button>
          <button class="btn primary" id="modal-ok">${esc(t('common.confirm'))}</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    const input = overlay.querySelector('#modal-input');
    input.focus();

    function finish(value) {
      overlay.remove();
      resolve(value);
    }
    overlay.querySelector('#modal-cancel').addEventListener('click', () => finish(null));
    overlay.querySelector('#modal-ok').addEventListener('click', () => finish(input.value.trim() || null));
    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') finish(input.value.trim() || null);
      if (ev.key === 'Escape') finish(null);
    });
    overlay.addEventListener('mousedown', (ev) => {
      if (ev.target === overlay) finish(null);
    });
  });
}

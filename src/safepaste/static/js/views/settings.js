// 設定頁：NER 引擎、LLM 模型與開關、PERSON 代碼前綴、介面語言。

import { api } from '../api.js';
import { t, setLang, getLang } from '../i18n.js';
import { esc, toast } from '../store.js';

const PERSON_PREFIXES = [
  { value: '客戶', labelKey: 'settings.person.option.client' },
  { value: '人物', labelKey: 'settings.person.option.person' },
  { value: '當事人', labelKey: 'settings.person.option.party' },
];

export async function render(root) {
  const settings = await api.get('/api/settings');

  root.innerHTML = `
    <h1 class="page-title">${esc(t('settings.title'))}</h1>
    <div class="card settings-form">
      <div class="field">
        <span class="field-label"><label>${esc(t('settings.ner.label'))}</label></span>
        <div class="radio-row">
          <label>
            <input type="radio" name="ner-engine" value="gliner" ${settings.ner_engine === 'gliner' ? 'checked' : ''}>
            ${esc(t('settings.ner.gliner'))}
          </label>
          <label>
            <input type="radio" name="ner-engine" value="ckip" ${settings.ner_engine === 'ckip' ? 'checked' : ''}>
            ${esc(t('settings.ner.ckip'))}
          </label>
          ${
            settings.ner_engine !== 'ckip'
              ? `
          <div class="ckip-note">
            <span>${esc(t('settings.ner.ckipNote'))}</span>
            <button class="btn small" id="enable-ckip-btn">${esc(t('settings.ner.ckipEnable'))}</button>
          </div>`
              : ''
          }
          <label>
            <input type="radio" name="ner-engine" value="off" ${settings.ner_engine === 'off' ? 'checked' : ''}>
            ${esc(t('settings.ner.off'))}
          </label>
        </div>
      </div>

      <div class="field">
        <span class="field-label"><label>${esc(t('settings.llm.label'))}</label></span>
        <div class="radio-row">
          <label>
            <input type="checkbox" id="llm-enabled" ${settings.llm_enabled ? 'checked' : ''}>
            ${esc(t('settings.llm.enabled'))}
          </label>
        </div>
        <div style="margin-top:10px">
          <span class="field-label"><label for="llm-model">${esc(t('settings.llm.model'))}</label></span>
          <input type="text" id="llm-model" value="${esc(settings.llm_model)}">
        </div>
      </div>

      <div class="field">
        <span class="field-label"><label for="person-prefix">${esc(t('settings.person.label'))}</label></span>
        <select id="person-prefix">
          ${PERSON_PREFIXES.map(
            (p) =>
              `<option value="${esc(p.value)}" ${settings.person_prefix === p.value ? 'selected' : ''}>${esc(
                t(p.labelKey),
              )}</option>`,
          ).join('')}
        </select>
        <div class="hint">${esc(t('settings.person.hint'))}</div>
      </div>

      <div class="field">
        <span class="field-label"><label for="ui-lang">${esc(t('settings.language.label'))}</label></span>
        <select id="ui-lang">
          <option value="zh_TW" ${getLang() === 'zh_TW' ? 'selected' : ''}>繁體中文</option>
          <option value="en" ${getLang() === 'en' ? 'selected' : ''}>English</option>
        </select>
      </div>

      <button class="btn primary" id="save-settings-btn">${esc(t('common.save'))}</button>
    </div>
  `;

  const ckipBtn = root.querySelector('#enable-ckip-btn');
  if (ckipBtn) {
    ckipBtn.addEventListener('click', () => {
      const radio = root.querySelector('input[name="ner-engine"][value="ckip"]');
      radio.checked = true;
    });
  }

  root.querySelector('#save-settings-btn').addEventListener('click', async () => {
    const nerEngine = root.querySelector('input[name="ner-engine"]:checked');
    const lang = root.querySelector('#ui-lang').value;
    const payload = {
      ner_engine: nerEngine ? nerEngine.value : settings.ner_engine,
      llm_model: root.querySelector('#llm-model').value.trim() || settings.llm_model,
      llm_enabled: root.querySelector('#llm-enabled').checked,
      person_prefix: root.querySelector('#person-prefix').value,
      language: lang,
    };
    try {
      await api.post('/api/settings', { json: payload });
    } catch {
      return;
    }
    toast(t('settings.saved'), 'success');
    if (lang !== getLang()) {
      await setLang(lang); // store lang 事件會觸發整頁重繪
    }
  });
}

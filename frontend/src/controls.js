import {awaitCompute, request} from './api.js';
import {el, display} from './dom.js';
import {COMPUTE_STATES, evidence} from './store.js';
import {status} from './widgets.js';

const fallback = field => field.kind === 'token' ? evidence.get() : field.initial;
function input(field) {
  if (field.kind === 'bool') return el('select', {name:field.name},
    el('option',{value:'true', selected:fallback(field) === true ? '' : undefined},'是'),
    el('option',{value:'false', selected:fallback(field) === false ? '' : undefined},'否'));
  if (field.kind === 'json') return el('textarea', {name:field.name, required:''}, JSON.stringify(fallback(field), null, 2));
  // optional 字段留空即沿用原窗，不设 required。
  const optional = field.kind === 'optional';
  const numeric = ['int','float','optional'].includes(field.kind);
  return el('input',{name:field.name, required:optional ? undefined : '', type:numeric ? 'number' : 'text',
    step:numeric ? 'any' : undefined, value:fallback(field) ?? ''});
}
function parse(form, fields) {
  const data = new FormData(form);
  return Object.fromEntries(fields.flatMap(field => {
    const raw = data.get(field.name);
    // 可选补录字段留空时不提交，交给后端沿用原窗。
    if (field.kind === 'optional' && String(raw).trim() === '') return [];
    const convert = ['int','float','optional'].includes(field.kind) ? Number :
      ['bool','json'].includes(field.kind) ? JSON.parse : String;
    return [[field.name, convert(raw)]];
  }));
}
function outcome(result) {
  const output = result.result || {};
  const branch = result.mode || output.mode;
  if (branch === '两路初筛') return '两路初筛（仅供巡查）· ' + display(output);
  if (branch === '三路复核') return '三路复核 · ' + display(output);
  return display(output);
}
export function actionForm(action, refresh) {
  const notice = status('');
  const button = el('button', {type:'submit'}, action.label);
  const form = el('form', {class:'action', id:action.name},
    el('h3',{},action.label), el('p',{},action.help),
    el('div',{class:'fields'},action.fields.map(field => el('label',{},
      el('span',{},field.label), input(field)))),
    button, notice);
  form.addEventListener('submit',async event => {
    event.preventDefault();
    button.disabled = true;
    notice.className = 'status';
    try {
      const data = await request(action.path, parse(form, action.fields));
      if (data.token && data.status === 'queued') {
        evidence.save(data.token);
        const result = await awaitCompute(data.token, current => {
          notice.textContent = COMPUTE_STATES[current.status] || current.status;
        });
        if (result.status === 'rejected') throw new Error(result.detail);
        notice.textContent = '任务 ' + data.token + ' · ' + outcome(result);
      } else {
        notice.textContent = action.success + ' · ' + display(data.code ?? data.status ?? data.window_code);
      }
      notice.classList.add('ok');
      await refresh();
    } catch (error) {
      notice.textContent = error.message;
      notice.classList.add('error');
    } finally { button.disabled = false; }
  });
  return form;
}

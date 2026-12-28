'use strict';
const $ = selector => document.querySelector(selector);
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
const names = {chrome:'Chrome', firefox:'Firefox', safari:'Safari'};
const icons = {
  chrome: '<circle cx="12" cy="12" r="11" fill="#ef4742"/><path fill="#16a367" d="M2.5 6.5 8 16l4 7A11 11 0 0 1 2.5 6.5"/> <path fill="#ffbc26" d="M12 7h9.8A11 11 0 0 1 11 23l5-9z"/><circle cx="12" cy="12" r="5" stroke="white" stroke-width="1.7" fill="#3381ed"/>',
  firefox: '<circle cx="12" cy="13" r="9.8" fill="#8253dc"/><path fill="#ff7e23" d="M6 1Q4 6 11 8L6 10Q7 19 16 15Q23 10 13 1Q23 4 23 14A11 10 0 0 1 1 13Q1 6 6 1"/><path fill="#ffb52a" d="M2 7Q1 20 18 17Q4 26 2 7"/>',
  safari: '<circle cx="12" cy="12" r="11" fill="#1294ed"/><circle cx="12" cy="12" r="9" fill="none" stroke="white" stroke-width="1.8" stroke-dasharray=".6 1.75"/><path fill="#fff" d="m5 19 5-9 4 4z"/><path fill="#f64046" d="m19 5-5 9-4-4z"/>'
};
const examples = [
  ['CSS','Safari 15.3 能直接用 CSS :has() 吗？'],
  ['API','Firefox 最早从哪版支持 FormData.has()？'],
  ['HTML','Chrome 从哪版开始支持 <dialog>？']
];
const log = $('#log'), welcome = $('#welcome'), input = $('textarea');
const recording = window.recording;
const turns = [];
let start, busy = false, selected = -1;

function details(panel, browser, index) {
  $('#turn').textContent = index < 0 ? '示例' : '第 ' + (index + 1) + ' 轮';
  $('#empty').hidden = !!panel;
  $('#detail').hidden = !panel;
  $('#versions').replaceChildren();
  if (!panel) {
    $('#zh').removeAttribute('href');
    $('#bcd').removeAttribute('href');
    $('#pointer').textContent = '';
    return;
  }
  $('#feature').textContent = panel.title;
  $('#key').textContent = panel.feature;
  for (const [key,name] of Object.entries(names)) {
    const btn = node(recording ? 'div' : 'button', '', 'row browser');
    btn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + icons[key] + '</svg>';
    btn.append(name, node('b', panel.versions[key]));
    btn.setAttribute('aria-current',String(key === browser));
    if (!recording) {
      const label = panel.title.startsWith('CSS 选择器 ') ? panel.title : panel.feature;
      const question = name + ' 最早从哪版支持 ' + label + '？';
      btn.title = question;
      btn.onclick = () => {
        if (matchMedia('(max-width:760px)').matches) $('.conversation').scrollIntoView();
        ask(question);
      };
      btn.disabled = busy;
    }
    $('#versions').append(btn);
  }
  $('#zh').href = panel.reference.zh;
  $('#bcd').href = panel.reference.bcd;
  $('#pointer').textContent = panel.reference.pointer;
  const version = panel.reference.version;
  $('#statement').hidden = !version;
  $('#statement').textContent = version ? 'version_added: "' + version + '"' : '';
}
function select(idx, follow = false) {
  selected = idx;
  const turn = turns[idx];
  details(turn.panel, turn.state.browser, idx);
  document.querySelectorAll('.reply').forEach((btn, n) =>
    btn.setAttribute('aria-pressed', String(idx === n)));
  if (follow && matchMedia('(max-width:760px)').matches) $('#evidence').focus();
}
function render(turn) {
  welcome.hidden = true;
  const idx = turns.push(turn) - 1;
  const btn = node('button', '', 'reply');
  const meta = node('span', '', 'meta');
  meta.innerHTML = '<svg aria-hidden="true"><use href="#mark"/></svg><b>CompatLens</b>';
  const label = turn.panel ? {supported:'支持',unsupported:'不支持',unknown:'查看条件'}[turn.status] : '需补充';
  meta.append(node('span', label, 'tag ' + turn.status), node('small', turn.panel ? '查看依据 ↗' : '查看说明'));
  btn.append(meta, turn.answer);
  btn.onclick = () => select(idx, true);
  log.append(node('div', turn.question, 'question'), btn);
  select(idx);
  log.scrollTop = log.scrollHeight;
  if (recording) return;
  $('#chips').replaceChildren();
  const followups = turn.state.feature && turn.state.browser ?
    ['最低要升到哪版？', ...Object.keys(names).filter(k => k !== turn.state.browser).map(k => '换成 ' + names[k] + ' 呢？')] :
    turn.state.feature ? Object.values(names).map(b => '换成 ' + b + ' 呢？') : examples.slice(0,2).map(x=>x[1]);
  for (const q of followups) {
    const chip = node('button', q);
    chip.onclick = () => ask(q);
    $('#chips').append(chip);
  }
  log.scrollTop = log.scrollHeight;
}
function setBusy(value) {
  busy = value;
  input.readOnly = busy;
  for (const b of document.querySelectorAll('#reset, #go, #chips button, #examples button, #versions button')) b.disabled = busy;
}
async function ask(raw) {
  const question = raw.trim();
  if (busy || !start || !question || recording) return;
  setBusy(true);
  const notice = $('#notice');
  notice.textContent = '';
  const waiting = node('div', '正在检索 MDN 并核对版本…','waiting');
  welcome.hidden = true;
  const pending = node('div', question, 'question');
  log.append(pending, waiting);
  log.scrollTop = log.scrollHeight;
  try {
    const result = await fetch('/api/ask', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({question, state:turns.at(-1)?.state || {}}),
    });
    if (!result.ok) throw Error('无法完成查询，请检查问题或新建对话后重试。');
    const turn = await result.json();
    pending.remove();
    waiting.remove();
    render(turn);
    input.value = '';
    input.style.height = '';
  } catch (err) {
    pending.remove();
    waiting.remove();
    welcome.hidden = !!turns.length;
    input.value = question;
    notice.textContent = err instanceof TypeError ? '未连接到本地服务，请检查连接后重试。' : err.message;
  } finally {
    setBusy(false);
    if (!matchMedia('(max-width:760px)').matches) input.focus({preventScroll:true});
  }
}
function reset() {
  turns.length = 0;
  selected = -1;
  welcome.hidden = false;
  log.replaceChildren(welcome);
  $('#chips').replaceChildren();
  input.value = '';
  input.style.height = '';
  $('#notice').textContent = '';
  details(start.example, 'safari', -1);
}
$('#copy').onclick = async () => {
  const btn = $('#copy'), old = btn.innerHTML;
  btn.disabled = true;
  try {
    await navigator.clipboard.writeText($('#pointer').textContent);
    btn.textContent = '已复制';
  } catch {
    const range = document.createRange();
    range.selectNodeContents($('#pointer'));
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    btn.textContent = '请手动复制';
  }
  setTimeout(() => { btn.innerHTML = old; btn.disabled = false; }, 1500);
};
function playback() {
  $('#reset').remove();
  const controls = $('#controls');
  const prev = node('button','← 上一轮'), next = node('button','下一轮 →');
  controls.replaceChildren(prev, node('span', '实测回放 · 可点击回答查看依据'), next);
  controls.classList.add('playback');
  function show(i) {
    select(i);
    document.querySelectorAll('.reply')[i].scrollIntoView({block:'nearest'});
  }
  for (const t of recording.turns) render(t);
  prev.onclick = () => show((selected + turns.length - 1) % turns.length);
  next.onclick = () => show((selected + 1) % turns.length);
}
async function init() {
  start = recording ? recording.start : await (await fetch('/api/start')).json();
  $('#dataset').textContent = 'BCD v' + start.version;
  $('#engine').textContent = recording ? '离线回放' : '本地推理 · Qwen2.5 7B';
  document.body.classList.add('ready');
  if (recording) return playback();
  for (const [label,q] of examples) {
    const btn = node('button');
    btn.append(node('span',label),q);
    btn.onclick = () => ask(q);
    $('#examples').append(btn);
  }
  $('#reset').onclick = reset;
  $('form').onsubmit = e => { e.preventDefault(); ask(input.value); };
  input.onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      ask(input.value);
    }
  };
  input.oninput = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; };
  reset();
}
init().catch(() => {
  $('#engine').textContent = '连接失败';
  $('#notice').textContent = '无法载入兼容性记录，请刷新页面。';
});

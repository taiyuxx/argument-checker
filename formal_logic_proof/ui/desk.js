// SPDX-License-Identifier: Zlib
'use strict';
const $ = (id) => document.getElementById(id),
  page = $('page'),
  modal = $('modal');
const rawKey = location.hash.slice(1);
let key = rawKey || sessionStorage.getItem('flp.session');
if (rawKey) {
  sessionStorage.setItem('flp.session', rawKey);
  history.replaceState(null, '', '/');
}
let zh = (localStorage.getItem('flp.lang') || navigator.language || 'en').startsWith('zh');
const t = (a, b) => (zh ? a : b);
const title = () => t('逻辑形式化证明', 'Formal Logic Proof');
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (s) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[s]
  );
const json = (v) => JSON.stringify(v, null, 2),
  clone = (v) => JSON.parse(JSON.stringify(v));
const routes = {
  new: ['新研究', 'New study'],
  cases: ['全部研究', 'All studies'],
  library: ['本地资料', 'Library'],
  mcp: ['连接 AI', 'Connect AI'],
  about: ['使用说明', 'About'],
  answer: ['结论', 'Result'],
  evidence: ['证据', 'Evidence'],
  model: ['论证', 'Model'],
  question: ['原问题', 'Question'],
};
const names = {
  active: ['收集中', 'Gathering'],
  returned: ['需复核', 'Review needed'],
  tested: ['已检验模型', 'Model tested'],
  checked: ['已核验 · 待定稿', 'Checked · pending'],
  preview: ['缺少 Lean', 'No Lean'],
  closed: ['已记录 · 含未决项', 'Unresolved'],
  final: ['已定稿', 'Finalized'],
  entailed: ['成立', 'Entailed'],
  refuted: ['不成立', 'Refuted'],
  open: ['两种结果均可能', 'Undetermined'],
  inconsistent: ['前提冲突', 'Inconsistent'],
  unknown: ['求解未决', 'Unknown'],
  observed: ['原文观察', 'Observation'],
  gap: ['缺少依据', 'Evidence gap'],
};
const roles = {
  supports: ['支持', 'Support'],
  against: ['反例', 'Against'],
  limits: ['限制', 'Limit'],
  alternative: ['替代解释', 'Alternative'],
  exclude: ['不适用', 'Exclude'],
  duplicate: ['重复', 'Duplicate'],
  gap: ['未取得', 'Unavailable'],
};
const icons = {
  plus: 'M12 4v16M4 12h16',
  book: 'M3 4h6l3 2 3-2h6v15h-6l-3 2-3-2H3z M12 6v15',
  folder: 'M3 6h7l2 2h9v12H3z M3 10h18',
  open: 'M8 16 20 4M10 4h10v10M5 8H3v13h13v-2',
  run: 'M5 12h14M13 6l6 6-6 6',
  loop: 'M20 9A8 8 0 1 0 20 16M20 4v6h-6',
  device: 'M8 4v4M16 4v4M5 8h14v3a7 7 0 0 1-14 0z M12 18v4',
  info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20M12 11v5 M12 7h.01',
  down: 'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4',
  import: 'M12 16V3m-5 5 5-5 5 5M4 17v4h16v-4',
  bars: 'M4 6h16M4 12h16M4 18h16',
  close: 'M5 5l14 14M5 19 19 5',
  quit: 'M12 2v10M7 5a9 9 0 1 0 10 0',
  dot: 'M5 12h14M12 5v14',
  switch: 'M2 16h5l9-9M18 16h4M7 16a1.5 1.5 0 1 0 .01 0M18 16a1.5 1.5 0 1 0 .01 0',
  lecture: 'M4 4h16v12H4zM12 16v5m-4 0h8M7 8h8m-8 4h4',
  aliases: 'M10 4H4v6l10 10 6-6zM7 7h.01 M13 4l8 8',
  records: 'M3 5h11M3 10h7M3 15h5M18 17l4 4M20 14a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  stations: 'M4 16h16M5 4v16M9 8l5 5 6-7m-4 0h4v4',
  quantifiers: 'M5 5h14M6 5l6 14 6-14M8 11h8',
  edit: 'M4 16 16 4l4 4L8 20H4z M14 6l4 4',
  copy: 'M8 8h12v13H8zM4 16V4h12',
  check: 'M4 12l5 5 11-11',
  find: 'M18 10A7 7 0 1 1 4 10a7 7 0 1 1 14 0M16 16l5 5',
  fork: 'M6 4v4q0 4 6 4v8M18 4v4q0 4-6 4',
  arrow: 'M7 17 17 7M7 7h10v10',
};
const icon = (k, other = '') =>
  `<svg class="icon ${other}" aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[k] || icons.dot}"/></svg>`;
const name = (k) => (names[k] ? t(...names[k]) : routes[k] ? t(...routes[k]) : k);
const btn = (a, label, ic, sty = '', id = '', attr = '') =>
  `<button type="button" class="${sty}" data-do="${a}" data-id="${esc(id)}" ${attr}>${ic ? icon(ic) : ''}${esc(label)}</button>`;
const code = (x) => `<pre>${esc(typeof x === 'string' ? x : json(x))}</pre>`;
const opts = (list, selected) =>
  Object.entries(list)
    .map(
      ([k, v]) =>
        `<option value="${esc(k)}" ${k === selected ? 'selected' : ''}>${esc(Array.isArray(v) ? t(...v) : v)}</option>`
    )
    .join('');
const select = (id, list, selected, cls = '') =>
  `<select class="${cls}" id="${id}">${opts(list, selected)}</select>`;
const field = (id, label, value = '', hint = '', kind = 'text') =>
  `<label>${esc(label)}<input type="${kind}" id="${id}" value="${esc(value)}" placeholder="${esc(hint)}"></label>`;
const area = (id, label, value = '', hint = '', rows = 3, cls = '') =>
  `<label>${esc(label)}<textarea spellcheck="false" class="${cls}" id="${id}" placeholder="${esc(hint)}" rows="${rows}">${esc(value)}</textarea></label>`;
const raw = (id, label, v, rows = 8) =>
  area(id, label, typeof v === 'string' ? v : json(v), '', rows, 'code');
const show = (label, body) => `<details><summary>${esc(label)}</summary>${body}</details>`;
const tag = (s, c = '') => `<span class="status ${c}">${esc(s)}</span>`;
const tone = (x) =>
  ['final', 'entailed', 'checked'].includes(x)
    ? 'good'
    : ['active', 'observed', 'tested'].includes(x)
      ? 'note'
      : x === 'returned' || x === 'inconsistent'
        ? 'bad'
        : 'wait';
const badge = (x) => tag(name(x), tone(x));
const notice = (msg, style = '') => `<div class="callout ${style}">${esc(msg)}</div>`;
const label = (text) => `<p class="small">${esc(text)}</p>`;
const val = (id) => $(id)?.value?.trim() || '';
const read = (id) => JSON.parse(val(id));
const cleanLink = (u) => {
  try {
    let url = new URL(u);
    return url.protocol === 'https:' ? url.href : '';
  } catch {
    return '';
  }
};
const link = (url, text) =>
  cleanLink(url)
    ? `<a href="${esc(cleanLink(url))}" rel="noopener noreferrer" target="_blank">${esc(text)} ${icon('arrow')}</a>`
    : esc(text);
const linked = (s) => {
  let out = '',
    at = 0;
  for (let m of String(s).matchAll(/\[([^\]\n]+)\]\((https:\/\/[^\s()]+)\)/g)) {
    out += esc(s.slice(at, m.index)) + link(m[2], m[1]);
    at = m.index + m[0].length;
  }
  return out + esc(s.slice(at));
};
let data,
  study = null,
  tab = 'question',
  screen = 'new',
  busy = false,
  toastTimer,
  mode = 'zh',
  found = [],
  drawerTitle = '',
  unsavedQuestion = '';
function alertUser(msg) {
  if (modal.open && $('dialogError')) {
    $('dialogError').textContent = msg;
    modal.scrollTop = 0;
    return;
  }
  $('toast').textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('toast').textContent = ''), 8000);
}
function popup(title, body, button = '') {
  drawerTitle = title;
  modal.innerHTML = `<div class="head between"><h2 id="modal-title">${esc(title)}</h2>${btn('close', '', 'close', 'quiet', '', 'aria-label="Close"')}</div><div class="inside"><div id="dialogError" class="error" role="alert"></div><div class="stack">${body}</div>${button ? '<div class="gap between">' + btn('close', t('取消', 'Cancel')) + button + '</div>' : ''}</div>`;
  if (!modal.open) modal.showModal();
}
async function request(packet, binary = false) {
  const res = await fetch('/api', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Trace-Key': key || '' },
    body: JSON.stringify(packet),
  });
  if (!res.ok) {
    let err = await res.text();
    try {
      err = JSON.parse(err).error;
    } catch {}
    throw Error(err || String(res.status));
  }
  if (binary) {
    const blob = await res.blob(),
      href = URL.createObjectURL(blob),
      a = document.createElement('a');
    a.download = decodeURIComponent(
      (res.headers.get('content-disposition') || '').split("''")[1] || 'FormalLogicProof'
    );
    a.href = href;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 20000);
    return;
  }
  return res.json();
}
async function perform(fn, message) {
  if (busy) return;
  busy = true;
  $('progress').hidden = false;
  $('busyText').textContent = message || t('正在处理…', 'Working…');
  document.body.setAttribute('aria-busy', 'true');
  try {
    await fn();
  } catch (e) {
    alertUser(e.message || String(e));
  } finally {
    if ($('progress')) $('progress').hidden = true;
    busy = false;
    document.body.removeAttribute('aria-busy');
  }
}
function go(s) {
  screen = s;
  $('rail').classList.remove('shown');
  page.focus({ preventScroll: true });
  window.scrollTo(0, 0);
  render();
}
const sealed = () => study && ['final', 'closed'].includes(study.phase);
const recent = (rows) =>
  rows
    .map(
      (v) =>
        `<button class="nav ${screen === 'study' && v.id === study?.case_id ? 'on' : ''}" data-do="load" data-id="${esc(v.id)}"><i class="dot ${tone(v.stage)}"></i><span class="clip">${esc(v.title)}</span></button>`
    )
    .join('');
function shell() {
  const nav = (k, i) => btn(k, name(k), i, 'nav ' + (screen === k ? 'on' : ''));
  document.title = title();
  $('rail').innerHTML = `<div class="brand"><img src="/logo.svg" alt=""><span>${title()}</span></div>
 ${btn('new', name('new'), 'plus', 'nav new')}${nav('cases', 'book')}${nav('library', 'folder')}${nav('mcp', 'device')}
 <div class="stem">${t('最近打开', 'RECENT STUDIES')}</div><div id="recent">${recent(data.cases) || label(t('还没有研究记录。', 'No studies yet.'))}</div>
 <div class="bottom">${nav('about', 'info')}</div>`;
  const light = (k) =>
    `<span class="chip ${data.info[k] ? 'good' : 'wait'}"><i class="dot"></i>${k === 'z3' ? 'Z3' : 'Lean'}</span>`;
  $('top').innerHTML =
    `${btn('rail', '', 'bars', 'quiet', '', 'id="railToggle" aria-label="Menu"')}<div class="bread">${screen === 'study' ? '<span>' + title() + ' /</span><strong class="clip">' + esc(study.title) + '</strong>' : name(screen)}</div>${light('z3')}${light('lean')}${btn('lang', t('EN', '中文'), null, 'quiet', '', 'id="lang"')}${btn('quit', t('退出', 'Quit'), 'quit', 'quiet')}`;
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
}
function diagram() {
  return `<svg class="diagram" viewBox="0 0 294 170" fill="none" aria-hidden="true">
 <defs><pattern id="pattern" width="15" height="15" patternUnits="userSpaceOnUse"><circle cx="6" cy="6" r=".8" fill="#464f52"/></pattern></defs>
 <path d="M5 3h275v164H5z" fill="url(#pattern)"/>
 <g stroke="#699288" stroke-width="1.6"><path d="M21 51h49c15 0 10 30 26 30h30m-105 30h49c15 0 10-30 26-30m30 0h27c17 0 13-45 30-45h45m-102 45h27c17 0 13 45 30 45h45" />
 <path stroke="#efb16b" stroke-dasharray="4 4" d="M126 81h112"/></g>
 <g stroke="#a4e2cc" fill="#233c34" stroke-width="1.5"><circle cx="21" cy="51" r="5"/><circle cx="21" cy="111" r="5"/><path d="M126 70l11 11-11 11-11-11z"/><circle cx="231" cy="36" r="5"/><circle cx="231" cy="126" r="5"/></g>
 <path stroke="#ffbf81" stroke-width="2.4" d="M238 76l10 10m0-10-10 10"/></svg>`;
}
const demos = {
  records: [
    '没查到，就等于没有吗？',
    'Not found, or not there?',
    'AI 只看了最近 15 条记录。如果论文排在第 16 条呢？',
    'The AI checked only the 15 newest records. What if the paper was 16th?',
    'good',
  ],
  stations: [
    '两站的时间都缩短了吗？',
    'Did both stations improve?',
    '逐一比较前后读数。平均值不能替代每个对象。',
    'Test each station separately instead of relying on an average.',
    'good',
  ],
  aliases: [
    '一个场馆，两个名字',
    'Two names, one venue',
    '试着排除一条零人记录，检查程序能否发现矛盾。',
    'See why dismissing an attendance record can hide a contradiction.',
    'wait',
  ],
  quantifiers: [
    '每个人学的是同一种语言吗？',
    'A shared language?',
    '把“每人有一个”换成“有一个供所有人”，结论改变吗？',
    'Find a counterexample when two quantifiers trade places.',
    'note',
  ],
  lecture: [
    '讲座与场馆',
    'Lecture and venue',
    '检查规则和触发条件。',
    'Check a rule and its antecedent.',
    'good',
  ],
  switch: [
    '开关与电灯',
    'Switch and lamp',
    '英文条件与推导。',
    'Test a simple implication in English.',
    'good',
  ],
};
function landing() {
  const cards = ['records', 'stations', 'quantifiers']
    .map((k) => {
      const v = demos[k];
      return `<button class="tile" data-do="demo" data-id="${k}"><span class="row ${v[4]}">${icon(k)}${icon('arrow', 'more')}</span><b>${t(v[0], v[1])}</b><small>${t(v[2], v[3])}</small></button>`;
    })
    .join('');
  return `<section class="hero">${diagram()}<div><div class="meta accent">${t('本地工作区', 'Local workspace')}</div>
 <h1>${t('你想核对什么？', 'What do you want to check?')}</h1><p>${t('给出一段材料，看看它能不能推出你的结论。', 'Does the conclusion follow from the evidence you have?')}</p></div></section>
 <section class="prompt"><textarea rows="3" id="q" maxlength="12000" aria-label="Question" placeholder="${t('写下研究问题，保留对象、条件和时间…', 'Enter your question, including scope and timing…')}">${esc(unsavedQuestion)}</textarea>
 <div class="between"><div class="row">${btn('import', t('导入研究', 'Import study'), 'import', 'quiet')}<small>${t('本机保存　·　Ctrl + Enter', 'Stored locally · Ctrl + Enter')}</small></div>${btn('create', t('建立研究', 'Create study'), 'run', 'primary')}</div></section>
 <div class="between sep"><h2>${t('用一个例子试试', 'Run an example')}</h2><small>${t('模拟材料 · 在本机实时计算', 'Synthetic evidence · Calculated locally')}</small></div>
 <div class="tiles">${cards}</div>
 <div class="wrap gap">${btn('compare', t('输入自己的前后数据', 'Compare your data'), 'stations', 'quiet')}${btn('demo', t('一个场馆，两个名字', 'Two names, one venue'), 'aliases', 'quiet', 'aliases')}${btn('demo', t('简单推导', 'Simple inference'), 'lecture', 'quiet', 'lecture')}${btn('demo', t('英文示例', 'English case'), 'switch', 'quiet', 'switch')}</div>
 ${!data.info.lean || !data.info.z3 ? notice(t('请确保终端能运行 z3 和 lean，再重启程序。', 'Check that z3 and lean are on PATH, then restart.'), 'warning') : ''}`;
}
function allCases() {
  return `<div class="between"><h1>${name('cases')}</h1>${btn('new', name('new'), 'plus', 'primary')}</div><div class="stack gap">${data.cases.map((s) => `<div class="row lineitem"><button class="quiet flex" data-do="load" data-id="${esc(s.id)}"><span class="clip">${esc(s.title)}</span></button>${badge(s.stage)}<span class="num">r${s.rev}</span><small>${new Date(s.edited).toLocaleDateString()}</small></div>`).join('') || notice(t('还没有研究，先试试示例。', 'Create a study or try an example.'))}</div>`;
}
function library() {
  return `<h1>${name('library')}</h1><p class="muted gap">${t('这里只显示你在本机导入的文件。', 'Only files imported on this computer appear here.')}</p>
 <div class="row gap"><input id="filter" placeholder="${t('按名称或校验值查找', 'Find by title or checksum')}">${btn('filter', t('查找', 'Find'), 'find')}</div><div id="shelf" class="gap"></div>`;
}
async function shelf() {
  const area = $('shelf');
  if (!area) return;
  const res = await request({ mode: 'library', query: val('filter') });
  area.innerHTML =
    res.items
      .map(
        (v) =>
          `<div class="row lineitem"><div class="flex"><strong>${esc(v.title)}</strong><div class="num clip">${v.kind.toUpperCase()} · ${Math.ceil(v.bytes / 1024)} KB · ${esc(v.hash)}</div>${v.url ? link(v.url, t('原始链接', 'Original')) : ''}</div>${btn('original', t('取回原件', 'Download'), 'down', '', v.hash)}</div>`
      )
      .join('') || notice(t('没有匹配的资料。', 'No matching documents.'));
}
function connection() {
  const v = data.config.mcpServers.formal_logic_proof;
  const toml =
    '[mcp_servers.formal_logic_proof]\ncommand = ' +
    JSON.stringify(v.command) +
    '\nargs = ' +
    JSON.stringify(v.args);
  return `<h1>${name('mcp')}</h1><p class="muted gap">${t('把下方启动配置加入你的 MCP 客户端。路径来自本次启动位置；移动程序后重新复制。', 'Add one of these configurations to your MCP client. Copy it again if you move the program.')}</p>
 <div class="box gap"><div class="between"><h3>Codex · TOML</h3>${btn('copy', t('复制', 'Copy'), 'copy', 'quiet', 'toml')}</div><pre id="toml">${esc(toml)}</pre>
 <div class="between"><h3>MCP · JSON</h3>${btn('copy', t('复制', 'Copy'), 'copy', 'quiet', 'config')}</div><pre id="config">${esc(json(data.config))}</pre></div>
 <div class="gap box"><div class="between"><h3>${t('连接后可以这样问', 'Try this after connecting')}</h3>${btn('copy', t('复制', 'Copy'), 'copy', 'quiet', 'prompt')}</div>
 <p id="prompt">${t('请用 formal_logic_proof 运行 records 示例，解释为什么不能从最近 15 条记录推出整座文献库里没有这篇论文。', 'Run the records example with formal_logic_proof and explain why 15 results cannot establish absence from the entire library.')}</p></div>
 ${notice(t('桌面应用不自带聊天模型。连接后，获准使用工具的 AI 可能读到本工作区的资料；私人研究请用独立工作区。', 'No language model is bundled. A connected agent may read this workspace. Keep sensitive work in a separate workspace.'), 'warning')}`;
}
function about() {
  return `<h1>${title()}</h1>
 <div class="stack space">
 <p>${t('写下你要判断的那句话。在「证据」中粘贴原文或导入本地文件，标明哪些内容支持它，哪些和它冲突。', 'State the claim. In Evidence, paste an excerpt or import a local file and identify what supports or contradicts the claim.')}</p>
 <p>${t('在「论证」中写出前提与结论。Z3 寻找前提成立而结论不成立的情形，Lean 核对形式证明。原文有没有被理解错，还要对照原句看。', 'In Model, specify the premises and conclusion. Z3 looks for counterexamples. Lean checks the formal proof. Compare the formal statements with the original passage yourself.')}</p>
 <p>${t('定稿只锁定本机记录。导出的 Word 会包含选段。需要修改时，请创建副本。', 'Finalizing locks a local record. Word reports include your excerpts. Fork a case to revise it.')}</p>
 <div class="wrap">${btn('demo', t('没查到，就等于没有吗？', 'Not found, or not there?'), 'records', 'quiet', 'records')}${btn('new', name('new'), 'plus')}</div>
 <div class="wrap"><a href="/contact" target="_blank" rel="noopener noreferrer">${t('联系作者', 'Contact')}</a><small>v${esc(data.info.version)}</small></div></div>`;
}

function casePage() {
  const s = study,
    phase = s.phase;
  return `<div class="between"><div class="row">${badge(phase)}<span class="num">r${s.revision}</span></div><div class="row">${btn('fork', t('创建副本', 'Fork'), 'fork', 'quiet')}${btn('download', sealed() ? t('导出 Word', 'Word') : t('导出草案', 'Word draft'), 'down', '', 'docx')}</div></div>
 <h1 class="gap">${esc(s.title)}</h1>
 <div class="tabs">${['question', 'evidence', 'model', 'answer'].map((k) => btn('tab', name(k) + (k === 'evidence' ? ' · ' + Object.keys(s.evidence).length : ''), null, tab === k ? 'on' : '', k)).join('')}</div>
 <div id="pane">${{ question: brief, evidence: sources, model: reason, answer: result }[tab]()}</div>`;
}
function brief() {
  let s = study;
  return `<div class="stack"><div class="box stack"><h3>${t('原始问题', 'Original question')}</h3><p>${esc(s.question)}</p>
 <div class="smallcaps">${t('范围与定义', 'Scope')}</div><p>${esc(s.plan.scope)}</p>
 <div class="smallcaps">${t('要核对的判断', 'Points to check')}</div>${Object.entries(s.plan.points)
   .map(([k, v]) => `<div class="row"><span class="evi">${esc(k)}</span><p>${esc(v)}</p></div>`)
   .join('')}
 ${s.semantics.map((x) => `<p class="callout">${esc(x.names.join(' = '))} · ${esc(x.period)} · ${esc([x.metric, ...(x.metric_aliases || [])].join(' / '))} ${esc(x.op)} ${esc(x.threshold)} ${esc(x.unit)} → ${esc(x.predicate)}</p>`).join('')}
 ${label(s.plan.route)}${label(s.plan.criteria)}</div>
 <div class="between">${sealed() ? '' : btn('editPlan', t('调整研究范围', 'Revise scope'), 'edit')}${btn('tab', t('核对证据', 'Review evidence'), 'run', 'primary', 'evidence')}</div>
 ${s.history.length ? show(t('修改记录', 'Change log'), code(s.history.join('\n'))) : ''}</div>`;
}
function sources() {
  const records = Object.entries(study.evidence);
  const issue = study.progress.unreviewed.length;
  return `${sealed() ? '' : `<div class="wrap">${btn('add', t('贴入原文', 'Add excerpt'), 'plus', 'primary')}${btn('localFile', t('导入本地文件', 'Import a file'), 'import')}${btn('reuse', t('从资料库选择', 'From library'), 'folder')}</div>`}
 <div class="between gap"><small>${records.length} ${t('条资料', 'sources')} · ${issue} ${t('条待处理', 'unreviewed')}</small>${btn('tab', t('进入论证', 'Open model'), 'run', 'quiet', 'model')}</div>
 <div class="gap">${
   records
     .map(([k, e]) => {
       let pending = study.progress.uncovered[k] || [];
       return `<article class="source"><div class="between"><div class="row flex"><span class="evi">${esc(k)}</span><h3>${esc(e.title)}</h3></div>
 <div class="wrap">${e.withdrawn ? tag(t('已撤回', 'Withdrawn'), 'wait') : ''}${e.reviews.length ? e.reviews.map((x) => tag(x.point + ' · ' + t(...roles[x.role]), x.role === 'supports' ? 'good' : 'wait')).join('') : tag(t('待复核', 'Unreviewed'), 'wait')}</div></div>
 <p class="small">${esc(e.level)} · ${esc(e.label)} ${e.url ? link(e.url, t('原文', 'Source')) : ''}</p>
 <div class="snippet">${esc(e.text)}</div>
 ${e.withdrawn ? notice(e.withdrawn, 'warning') : ''}
 ${pending.length ? notice(t('仍有未核对的部分：', 'Uncovered passages: ') + pending.map((x) => x.start + '–' + x.end + ' ' + x.preview).join(' / '), 'warning') : ''}
 ${e.reviews.length ? show(t('引文及理由', 'Quotations & basis'), e.reviews.map((r) => `<div class="lineitem">${esc(r.where)} · ${esc(r.why)} ${esc(r.effect)}${r.quote ? code(r.quote) : ''}</div>`).join('')) : ''}
 <div class="between gap"><div class="wrap">${e.raw_hash ? btn('original', t('原件', 'Original'), 'down', 'quiet', e.raw_hash) : ''}${btn('full', t('查看全文段', 'View passage'), 'book', 'quiet', k)}${!sealed() && !e.withdrawn ? btn('withdraw', t('撤回', 'Withdraw'), null, 'quiet warn', k) : ''}</div>${!sealed() ? btn('review', t('核对并分类', 'Review'), 'edit', '', k) : ''}</div></article>`;
     })
     .join('') ||
   `<div class="empty">${t('先导入一段足以影响判断的原文。', 'Add the first passage that could change the conclusion.')}</div>`
 }</div>`;
}
function problems() {
  const s = study,
    flags = s.progress.flags || [];
  return (
    (s.progress.unreviewed.length
      ? notice(
          t('以下资料还未核对：', 'Not yet reviewed: ') + s.progress.unreviewed.join(' / '),
          'warning'
        )
      : '') + flags.map((x) => notice(x, 'danger')).join('')
  );
}
function defaultSpec() {
  const id = Object.entries(study.evidence).find(([k, e]) =>
    e.reviews.some((r) => r.role === 'supports' && r.point === 'P1')
  )?.[0];
  return {
    change: t('核对各项判断', 'Check the statements'),
    vars: {},
    claims: Object.fromEntries(
      Object.entries(study.plan.points).map(([key, text]) => [
        key,
        key === 'P1' && id
          ? { goal: 'observation', observations: [id], back: text, premises: [] }
          : { goal: 'gap', back: text, premises: [] },
      ])
    ),
  };
}
function reason() {
  const s = study,
    p = s.phase;
  const model = s.last_spec || defaultSpec();
  const checked = ['tested', 'checked', 'preview', 'closed', 'final'].includes(p);
  return `${problems()}
 ${
   s.claims
     ? Object.entries(s.claims)
         .map(
           ([
             k,
             c,
           ]) => `<div class="box stack gap"><div class="between"><span class="evi">${esc(k)}</span>${s.claim_scope === 'rejected_trial' ? tag(t('局部推导 · 未通过整体验证', 'Rejected · partial inference'), 'bad') : s.claim_scope === 'previous_trial' ? tag(t('历史判断', 'Earlier result'), 'wait') : badge(c.status)}</div>
 <h3>${esc(c.translated)}</h3>${c.reading ? label(c.reading) : ''}
 ${c.counterexample ? show(t('查看反例', 'Counterexample'), code(c.counterexample)) : ''}${c.example ? show(t('可行取值', 'Example assignment'), code(c.example)) : ''}
 ${c.citations?.length ? show(t('前提与出处', 'Premises & citations'), code(c.citations)) : ''}</div>`
         )
         .join('')
     : ''
 }
 ${p === 'active' && s.last_round ? notice(t('这些是上一轮记录。资料或范围已改变，需重新检验。', 'These are previous results. Re-test after a change.'), 'warning') : ''}
 ${
   sealed() || p === 'checked'
     ? `<div class="wrap gap">${btn('tab', t('前往结论', 'View result'), 'run', 'primary', 'answer')}${!sealed() ? btn('return', t('退回修改', 'Revise')) : ''}</div>`
     : `<div class="between gap"><h2>${t('论证模型', 'Argument model')}</h2><div class="wrap">${btn('simple', t('条件推导', 'Implication'), 'edit')}${btn('observation', t('只报原文', 'Quote only'), 'book')}</div></div>
 <p class="small gap">${t('没有足够依据时请保留未决项。下方可编辑结构化公式，也可以由连接的 AI 客户端填写。', 'Keep unknowns open. Edit the formal spec below or let a connected AI client supply it.')}</p>
 <div class="gap">${raw('spec', 'JSON', model, 11)}</div>
 <div class="between gap">${btn('guide', t('查看写法', 'Examples'), 'info', 'quiet')}${btn('test', t('检查前提和反例', 'Test with Z3'), 'run', checked ? '' : 'primary')}</div>`
 }
 ${
   p === 'tested'
     ? `<div class="gap box stack"><h2>${t('检查最终措辞', 'Review the exact wording')}</h2>${Object.entries(
         s.claims
       )
         .map(
           ([
             k,
             c,
           ]) => `<div class="stack">${area('answer' + k, k + ' · ' + name(c.status), s.last_answers?.[k]?.text || (c.status === 'observed' ? '{{原文}}' : c.status === 'gap' ? t('现有资料不足，无法确认。', 'The evidence is insufficient.') : '{{结论}}'), '', 2)}
 ${['gap', 'open'].includes(c.status) ? field('missing' + k, t('未决条件（推不出时说明原因）', 'What remains unknown?'), s.last_answers?.[k]?.missing || '') : ''}</div>`
         )
         .join('')}
 ${label(t('“{{结论}}”会按计算结果生成判定。“{{原文}}”保留引文。可在锁定前查看完整文字。', '{{结论}} inserts the computed verdict; {{原文}} uses the original quote. Review the complete wording before finalizing.'))}
 ${area('alignment', t('原意核对：范围和条件是否保持一致？', 'Alignment: check scope, negation and conditions'), s.alignment || '', t('说明公式如何对应原始问题', 'How does this match the question?'), 2)}
 ${btn('verify', t('核验已写好的文字', 'Check with Lean'), 'check', 'primary')}</div>`
     : ''
 }
 ${s.last_round ? `<div class="gap">${show(t('本轮公式与证据对应', 'Formal record'), code(s.last_round.claims))}${s.last_round.lean ? show('Lean', code(s.last_round.lean.source) + code(s.last_round.lean.output)) : ''}</div>` : ''}`;
}
function result() {
  const s = study;
  const answer = s.answer
    ? `<section class="box stack"><div class="between">${badge(s.phase)}${s.proof ? tag(s.proof.logic === 'passed' ? 'Lean · ' + s.proof.points.join(' / ') : t('无演绎证明', 'No deduction'), s.proof.covered ? 'good' : 'note') : ''}</div>
 <div class="answer" id="finaltext">${linked(s.answer)}</div>
 ${s.proof?.unproved?.length ? label(t('原文观察或未决项，不计为已证明：', 'Observations / unproved: ') + s.proof.unproved.join(', ')) : ''}
 ${s.proof ? show(t('正文校验值', 'Body checksum'), code(s.proof.body)) : ''}
 <div class="between">${btn('copy', t('复制原文', 'Copy exact text'), 'copy', 'quiet', 'answer')}
 ${s.phase === 'checked' ? `<div class="wrap">${btn('return', t('退回修改', 'Revise'))}${btn('publish', t('在本机定稿', 'Finalize locally'), 'check', 'primary')}</div>` : ''}</div></section>`
    : `<div class="empty">${t('还没有可交付的答复。', 'There is no finalized answer yet.')}<div class="gap">${btn('tab', t('检查证据', 'Evidence'), 'book', '', 'evidence')} ${btn('tab', t('检查论证', 'Model'), 'run', 'primary', 'model')}</div></div>`;
  return (
    problems() +
    answer +
    `<div class="gap wrap">${btn('download', sealed() ? t('Word 文档', 'Word report') : t('Word 草案', 'Word draft'), 'down', '', 'docx')}
 ${s.last_round?.lean || s.last_round?.pending_lean ? btn('download', 'Lean', 'down', '', 'lean') : ''}
 ${Object.values(s.last_round?.claims || {}).some((c) => c.z?.script) ? btn('download', 'SMT-LIB', 'down', '', 'smt2') : ''}
 ${btn('download', t('审计记录', 'Audit JSON'), 'down', '', 'json')}</div>
 <p class="small gap">${t('文档会包含引用的原文和你的研究记录。分享前请检查隐私。逻辑通过并不代表现实前提为真。', 'Reports include excerpts and case history. Check privacy before sharing. A valid deduction does not verify empirical premises.')}</p>`
  );
}
function render() {
  shell();
  page.innerHTML = { new: landing, cases: allCases, library, mcp: connection, about, study: casePage }[
    screen
  ]();
  if (screen === 'library') shelf().catch((e) => alertUser(e.message));
}
async function apply(s, next = '') {
  study = s;
  if (modal.open) modal.close();
  if (next) tab = next;
  const update = await request({ mode: 'case', action: 'list' });
  data.cases = update.cases;
  go('study');
}
async function act(action, body = {}, next = '') {
  const result = await request({
    action,
    id: study?.case_id,
    payload: { ...body, rev: study?.revision },
  });
  await apply(result, next);
}
function openReview(id) {
  const e = study.evidence[id];
  const prior = e.reviews[0] || {};
  const initial = prior.role || (!e.usable ? 'gap' : 'supports');
  const choices = e.withdrawn
    ? { gap: roles.gap }
    : !e.usable
      ? { exclude: roles.exclude, gap: roles.gap, duplicate: roles.duplicate }
      : roles;
  const advanced = !!(
    e.arms?.length ||
    Object.keys(e.signals || {}).length ||
    e.reviews.length > 1 ||
    study.progress.uncovered[id]
  );
  let init = e.reviews.length
    ? e.reviews.map((r) => {
        const { anchor, selected, ...fields } = r;
        return fields;
      })
    : [
        {
          point: Object.keys(study.plan.points)[0],
          role: initial,
          where: e.level,
          quote: e.text.slice(0, 1600),
          why: '',
          ...(e.arms?.length ? { arms: Object.fromEntries(e.arms.map((k) => [k, ''])) } : {}),
          ...(Object.keys(e.signals || {}).length
            ? {
                checks: Object.fromEntries(
                  Object.keys(e.signals).map((k) => [k, { kind: 'material', why: '' }])
                ),
              }
            : {}),
        },
      ];
  popup(
    id + ' · ' + e.title,
    label(
      t(
        '核对原文的位置、对象与条件。请先核查反例。',
        'Match the quote, subject, conditions and any contrary passages.'
      )
    ) +
      code(e.text) +
      (Object.keys(e.signals || {}).length
        ? show(t('需要复核的片段', 'Signals to review'), code(e.signals))
        : '') +
      (study.progress.uncovered[id]
        ? notice(
            t('未覆盖的字符区间：', 'Uncovered ranges: ') +
              study.progress.uncovered[id].map((v) => v.start + '–' + v.end).join(' / '),
            'warning'
          )
        : '') +
      `<div class="cols"><label>${t('对应命题', 'Point')}${select('rPoint', Object.fromEntries(Object.keys(study.plan.points).map((k) => [k, k])), prior.point)}</label><label>${t('证据关系', 'Relation')}${select('rRole', choices, initial)}</label></div>` +
      field(
        'rWhere',
        t('出处：页、段、句或表格位置', 'Page, paragraph, sentence or table'),
        prior.where || e.level
      ) +
      area(
        'rQuote',
        t('连续原句（必须逐字相符）', 'Exact excerpt'),
        prior.quote || (e.usable ? e.text.slice(0, 1600) : ''),
        '',
        3
      ) +
      area('rWhy', t('这条材料说明了什么？', 'Why is it relevant?'), prior.why, '', 2) +
      area(
        'rEffect',
        t(
          '对结论的影响（反例、限制和缺口必填）',
          'Impact on the answer, required for objections and gaps'
        ),
        prior.effect || '',
        '',
        2
      ) +
      field('rOf', t('如果重复，注明原件编号', 'Duplicate of, if applicable'), prior.of || '', 'E1') +
      (advanced
        ? label(
            t(
              '此处有多条引文、未覆盖范围、信号或表格。请使用完整列表同时核对。',
              'Multiple reviews, spans, signals or table cells may need the full editor.'
            )
          )
        : '') +
      show(
        t('完整列表 · 多条引文、表格与范围', 'Advanced · multiple quotes, tables & scope'),
        raw('rList', 'JSON', init, 10) +
          label(
            t(
              '保存完整列表会替代上方单条设置。每个信号注明 kind 和 why。背景片段可用 context 指定起止字符与理由。',
              'The full list replaces the simple form. For every signal set kind and why. For background set context with start, end and why.'
            )
          ) +
          btn('saveList', t('保存完整列表', 'Save full list'), 'check', '', id)
      ),
    btn(
      'saveReview',
      t('保存这项判断', 'Save review'),
      'check',
      'primary',
      id,
      e.reviews.length > 1 ? 'disabled' : ''
    )
  );
}
function briefEdit() {
  const plan = { ...study.plan, semantics: study.semantics };
  delete plan.direction;
  for (const x of Object.values(plan.comparisons || {})) delete x.verb;
  popup(
    t('调整研究范围', 'Revise scope'),
    label(
      t(
        '保留原问题。这里更新范围、命题与定义，并重新检查全部证据。',
        'Keep the original question. Changing scope reopens all evidence.'
      )
    ) +
      area('direction', t('修改原因', 'Reason'), '', undefined, 2) +
      raw('plan', 'JSON', plan, 14),
    btn('revise', t('保存调整', 'Revise'), 'check', 'primary')
  );
}
function simple() {
  if (Object.keys(study.plan.points).length !== 1 || !study.plan.points.P1)
    throw Error(t('多个命题请使用模型编辑器。', 'Use the model editor for multiple points.'));
  popup(
    t('从两个前提推导', 'Conditional deduction'),
    label(
      t(
        '例：若有讲座，甲馆就开馆。今天有讲座。因此今天甲馆开馆。请先为规则和事实登记引文。',
        'Example: If it rains, the match stops. It rains. Match both inputs to reviewed evidence.'
      )
    ) +
      field('ante', t('条件 A', 'Antecedent A'), '', t('有讲座', 'it rains')) +
      field('cons', t('结果 B', 'Consequent B'), '', t('甲馆开馆', 'the match stops')) +
      field('refRule', t('如果 A 则 B 的出处', 'Source for A → B'), 'E1') +
      field('refFact', t('事实 A 的出处', 'Source for A'), 'E1'),
    btn('buildRule', t('填入公式', 'Build model'), 'run', 'primary')
  );
}

function localFile(title = '', hash = '') {
  popup(
    t('导入本地文件', 'Import a file'),
    (hash
      ? `<div>${esc(title)}</div>`
      : `<label>${t('PDF（最多 24 MiB）或 UTF-8 文本（最多 2 MiB）', 'PDF (24 MiB) or UTF-8 text (2 MiB)')}<input type="file" id="file" accept=".pdf,.txt,.md"></label>`) +
    `<div class="cols">${field('from', t('起始页或行', 'First page or line'), '1', '', 'number')}${field('to', t('末页或行（可留空）', 'Last page or line (optional)'), '', '', 'number')}</div>` +
    label(t('完整文件保存在本机。只把所选内容加入论证，默认取 PDF 一页或文本 20 行。', 'The full file stays on this computer. Only the selected passage enters the case: one PDF page or 20 lines by default.')),
    btn('importFile', t('导入', 'Import'), 'import', 'primary', hash)
  );
}
async function actOn(action, id) {
  switch (action) {
    case 'rail':
      $('rail').classList.toggle('shown');
      return;
    case 'new':
    case 'cases':
    case 'library':
    case 'mcp':
    case 'about':
      if (screen === 'new' && $('q')) unsavedQuestion = $('q').value;
      if (action === 'cases') data.cases = (await request({ action: 'list' })).cases;
      go(action);
      return;
    case 'lang':
      if (screen === 'new' && $('q')) unsavedQuestion = $('q').value;
      zh = !zh;
      localStorage.setItem('flp.lang', zh ? 'zh' : 'en');
      render();
      return;
    case 'close':
      modal.close();
      return;
    case 'quit':
      popup(
        t('退出应用', 'Quit Formal Logic Proof'),
        label(
          t(
            '已保存的研究会保留。关闭服务后可直接关闭当前标签页。',
            'Saved studies are kept. You can close this tab after stopping the local server.'
          )
        ),
        btn('end', t('关闭本机服务', 'Stop local server'), 'quit', 'primary')
      );
      return;
    case 'end':
      await request({ mode: 'quit' });
      clearInterval(heartbeat);
      clearTimeout(toastTimer);
      modal.close();
      document.body.innerHTML =
        '<main><section id="page"><h2>' +
        t('已退出，可以关闭此页。', 'Stopped. You may close this tab.') +
        '</h2></section></main>';
      return;
    case 'filter':
      return shelf();
    case 'original':
      return request({ mode: 'original', hash: id }, true);
    case 'copy': {
      const content = id === 'answer' ? study.answer : $(id).textContent;
      try {
        await navigator.clipboard.writeText(content);
        alertUser(t('已复制', 'Copied'));
      } catch {
        popup(t('选择并复制', 'Select and copy'), code(content));
      }
      return;
    }
    case 'demo':
      await apply(await request({ mode: 'example', key: id }), 'answer');
      return;
    case 'compare': {
      popup(
        t('用自己的数据做比较', 'Compare your data'),
        label(
          t(
            '每个对象使用相同的单位。输入整数；未知的一行保留名称，两次测量都留空。结论只针对录入值。',
            'Use a common unit and whole numbers. Keep the name but leave both values blank for an unknown pair.'
          )
        ) +
          '<div class="cols">' +
          field('metric', t('指标', 'Metric'), '', t('等候时间', 'Wait time')) +
          field('unit', t('单位', 'Unit'), '', t('分钟', 'Minutes')) +
          select(
            'quantity',
            { all: t('所有对象', 'Every item'), any: t('至少一个', 'At least one') },
            'all'
          ) +
          select(
            'direction',
            { down: t('下降（严格小于）', 'Decreased'), up: t('上升（严格大于）', 'Increased') },
            'down'
          ) +
          '</div>' +
          '<div id="pairs" class="stack"></div>' +
          btn('pairAdd', t('再加入一个对象', 'Add item'), 'plus'),
        btn('pairGo', t('检查这些数据', 'Check data'), 'run', 'primary')
      );
      await actOn('pairAdd');
      await actOn('pairAdd');
      return;
    }
    case 'pairAdd': {
      let n = $('pairs').childElementCount;
      if (n >= 12) throw Error(t('最多 12 个对象', 'Maximum 12 items'));
      let r = document.createElement('div');
      r.className = 'cols3';
      r.innerHTML =
        field('obj' + n, t('对象 ', 'Item ') + (n + 1), '', t('名称', 'Name')) +
        field('x' + n, t('前测', 'Before'), '', '', 'number') +
        field('y' + n, t('后测', 'After'), '', '', 'number');
      $('pairs').append(r);
      return;
    }
    case 'pairGo': {
      const rows = Array.from($('pairs').children, (_, i) => ({
        name: val('obj' + i),
        before: val('x' + i),
        after: val('y' + i),
      })).filter((v) => v.name || v.before || v.after);
      if (!val('unit') || !val('metric'))
        throw Error(t('请填写指标和单位。', 'Please specify the metric and unit.'));
      const r = await request({
        mode: 'comparison',
        data: {
          metric: val('metric'),
          unit: val('unit'),
          quantifier: val('quantity'),
          direction: val('direction'),
          rows,
        },
      });
      await apply(r, 'answer');
      return;
    }
    case 'import':
      popup(
        t('导入新的研究', 'Import a new study'),
        label(
          t(
            '导入示例结构。不会加载外部代码或继承外部验证结果。',
            'Import a declarative example. No scripts or previous verification results are trusted.'
          )
        ) +
          `<div class="wrap">${Object.keys(demos)
            .map((k) => btn('exampleText', t(demos[k][0], demos[k][1]), null, '', k))
            .join('')}</div>` +
          raw('importText', 'JSON', '', 13),
        btn('importStudy', t('读取为新研究', 'Import'), 'import', 'primary')
      );
      return;
    case 'exampleText':
      $('importText').value = json(await request({ mode: 'template', key: id }));
      return;
    case 'importStudy':
      await apply(await request({ mode: 'model', study: read('importText') }), 'model');
      return;
    case 'create': {
      const q = val('q');
      if (!q) {
        $('q').focus();
        throw Error(t('先写下问题。', 'Enter your question.'));
      }
      popup(
        t('核对原问题', 'Check your question'),
        field('title', t('研究名称', 'Title'), q.slice(0, 48)) +
          area('question', t('原问题', 'Question'), q) +
          area('scope', t('对象、时间和条件', 'Scope'), q.slice(0, 1800), '', 2) +
          area('points', t('逐行写下要检验的判断', 'One point per line'), q.slice(0, 750), '', 3) +
          show(
            t('可选：别名和数值判据', 'Optional: aliases and measurement'),
            label(
              t(
                '例：同一场馆两个名称，今天至少有 1 名读者获准入内才算开馆。',
                'Example: Two names, one venue. One admitted reader is enough to count as open.'
              )
            ) +
              raw('rules', 'JSON', [], 3) +
              btn('fillAlias', t('填入示例判据', 'Use example'))
          ),
        btn('createNow', t('保存并继续', 'Save and continue'), 'run', 'primary')
      );
      return;
    }
    case 'fillAlias':
      $('rules').value = json((await request({ mode: 'template', key: 'aliases' })).plan.semantics);
      return;
    case 'createNow': {
      const points = Object.fromEntries(
        val('points')
          .split('\n')
          .map((x) => x.trim())
          .filter(Boolean)
          .map((v, i) => ['P' + (i + 1), v])
      );
      const s = await request({
        action: 'new',
        payload: {
          title: val('title'),
          question: val('question'),
          scope: val('scope'),
          points,
          semantics: read('rules'),
        },
      });
      unsavedQuestion = '';
      await apply(s, 'evidence');
      return;
    }
    case 'load': {
      let s = await request({ action: 'status', id });
      study = s;
      tab =
        sealed() || s.phase === 'checked' || s.phase === 'preview'
          ? 'answer'
          : s.phase === 'tested' || s.phase === 'returned'
            ? 'model'
            : 'question';
      go('study');
      return;
    }
    case 'tab':
      tab = id;
      render();
      return;
    case 'fork':
      await act('fork', {}, 'question');
      return;
    case 'editPlan':
      briefEdit();
      return;
    case 'revise':
      await act('revise', { ...read('plan'), direction: val('direction') }, 'question');
      return;
    case 'add':
      popup(
        t('登记一段原文', 'Register an excerpt'),
        field('title', t('材料名称', 'Source title')) +
          area('content', t('选段原文', 'Source text'), '', '', 6) +
          field('sourceurl', t('出处链接（可选，仅作引用）', 'Source URL (optional, citation only)')) +
          field('level', t('页码、章节或段落', 'Page, section or paragraph')) +
          select(
            'sourcekind',
            {
              pasted: t('我提供的资料', 'Supplied material'),
              given: t('原问题中逐字给出的内容', 'Quoted from the original question'),
              hypothetical: t('假设材料，不当作事实', 'Hypothetical, not observed'),
            },
            'pasted'
          ),
        btn('saveSource', t('保存材料', 'Save source'), 'check', 'primary')
      );
      return;
    case 'saveSource': {
      let u = val('sourceurl'),
        kind = val('sourcekind');
      if (u && kind === 'pasted') kind = 'external';
      await act(
        'source',
        { records: [{ title: val('title'), text: val('content'), level: val('level'), url: u, kind }] },
        'evidence'
      );
      return;
    }
    case 'full': {
      const e = study.evidence[id];
      popup(e.title, label(e.level) + code(e.text) + (e.raw_hash ? code(e.raw_hash) : ''));
      return;
    }
    case 'reuse': {
      const r = await request({ mode: 'library' });
      found = r.items;
      popup(
        t('选择已保存的原件', 'Saved sources'),
        r.items
          .map(
            (v, i) =>
              `<div class="row"><div class="flex">${esc(v.title)}</div>${btn('choose', t('选择', 'Select'), 'plus', '', i)}</div>`
          )
          .join('') || label(t('还没有保存过原件。', 'No saved holdings.'))
      );
      return;
    }
    case 'localFile':
      localFile();
      return;
    case 'choose': {
      const r = found[Number(id)];
      localFile(r.title, r.hash);
      return;
    }
    case 'importFile': {
      const file = $('file')?.files[0];
      let item = { start: Number(val('from') || 1), end: Number(val('to') || 0) };
      if (file) {
        if (file.size > 24 * 1024 * 1024) throw Error(t('文件大于 24 MiB', 'File exceeds 24 MiB'));
        const base = await new Promise((yes, no) => {
          let r = new FileReader();
          r.onload = () => yes(r.result.split(',')[1]);
          r.onerror = () => no(Error('Cannot read file'));
          r.readAsDataURL(file);
        });
        item.data = base;
        item.title = file.name;
      } else if (id) {
        item.hash = id;
      } else {
        throw Error(t('请选择本地文件。', 'Choose a local file.'));
      }
      await act('import_local', { file: item }, 'evidence');
      return;
    }
    case 'review':
      openReview(id);
      return;
    case 'saveReview': {
      const role = val('rRole');
      let r = { role, point: val('rPoint'), where: val('rWhere'), why: val('rWhy') };
      if (!['gap', 'duplicate'].includes(role) && val('rQuote')) r.quote = val('rQuote');
      if (['limits', 'gap', 'against', 'alternative'].includes(role)) r.effect = val('rEffect');
      if (role === 'duplicate') r.of = val('rOf');
      await act('review', { reviews: { [id]: [r] } }, 'evidence');
      return;
    }
    case 'saveList':
      await act('review', { reviews: { [id]: read('rList') } }, 'evidence');
      return;
    case 'withdraw':
      popup(
        t('撤回这项证据', 'Withdraw evidence'),
        label(
          t(
            '撤回会让依赖它的结论失效；原文仍保留在审计记录中。',
            'Dependent claims will need review; the passage stays in the record.'
          )
        ) + area('why', t('更正或撤回理由', 'Reason')),
        btn('withdrawNow', t('撤回并重审', 'Withdraw'), 'loop', 'warn', id)
      );
      return;
    case 'withdrawNow':
      await act('withdraw', { id, reason: val('why') }, 'evidence');
      return;
    case 'guide': {
      let x = await request({ mode: 'template', key: 'lecture' });
      popup(
        t('模型示例', 'Example spec'),
        label(
          t(
            'P1 是第一个要检查的判断。vars 说明 A、B 各指什么，refs 标明这句话依据哪条材料。',
            'P1 is the first claim. vars defines A and B; refs points to the evidence for each premise.'
          )
        ) +
          code(x.spec) +
          label(t('不要直接沿用示例的事实。', 'Do not copy the facts into a different study.'))
      );
      return;
    }
    case 'simple':
      simple();
      return;
    case 'buildRule': {
      let a = val('ante'),
        b = val('cons');
      if (!a || !b || a === b)
        throw Error(t('请填入两个不同的命题。', 'Enter two distinct propositions.'));
      $('spec').value = json({
        change: t('检验条件推导', 'Test the stated implication'),
        vars: { A: ['Bool', a], B: ['Bool', b] },
        claims: {
          P1: {
            goal: 'B',
            back: b,
            premises: [
              {
                expr: 'implies(A,B)',
                refs: [val('refRule')],
                reason: t('如果', 'If ') + a + t('，则', ', then ') + b,
              },
              { expr: 'A', refs: [val('refFact')], reason: a },
            ],
          },
        },
      });
      modal.close();
      return;
    }
    case 'observation':
      $('spec').value = json(defaultSpec());
      return;
    case 'test':
      await act('test', read('spec'), 'model');
      return;
    case 'verify': {
      let answers = {};
      for (const [k, v] of Object.entries(study.claims))
        answers[k] = { status: v.status, text: val('answer' + k), missing: val('missing' + k) };
      await act('verify', { ...read('spec'), answers, alignment: val('alignment') }, 'answer');
      return;
    }
    case 'return':
      await act(
        'return',
        { reason: t('重新核对文字或证据。', 'Revise the wording or the evidence.') },
        'model'
      );
      return;
    case 'publish':
      await act('publish', { receipt: study.receipt }, 'answer');
      return;
    case 'download':
      return request({ mode: 'download', id: study.case_id, rev: study.revision, format: id }, true);
  }
}
document.addEventListener('click', (e) => {
  const node = e.target.closest('button[data-do]');
  if (!node || node.disabled) return;
  const a = node.dataset.do;
  if (a === 'close') {
    modal.close();
    return;
  }
  const progress = ['demo', 'verify'].includes(a)
    ? t('正在计算并核对证明…', 'Running the proof checks…')
    : a === 'fetchNow'
      ? t('正在读取并核对原件…', 'Reading the source…')
      : null;
  perform(() => actOn(a, node.dataset.id), progress);
});
document.addEventListener('keydown', (e) => {
  if (e.isComposing || e.key !== 'Enter') return;
  if (e.target.id === 'q' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    perform(() => actOn('create'));
  }
  if (e.target.id === 'terms') {
    e.preventDefault();
    perform(() => actOn('searchNow'));
  }
  if (e.target.id === 'filter') {
    e.preventDefault();
    perform(shelf);
  }
});
const heartbeat = setInterval(() => {
  if (!busy) request({ mode: 'ping' }).catch(() => {});
}, 180000);
async function init() {
  try {
    data = await request({ mode: 'boot' });
    render();
  } catch (e) {
    page.innerHTML = notice(
      t(
        '无法连接本机服务。请从程序图标重新启动，不要从旧地址打开。',
        'Local service unavailable. Reopen from the launcher, not an old link.'
      ),
      'warning'
    );
    clearInterval(heartbeat);
  }
}
init();

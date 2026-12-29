/* PaperForge 前端：四步向导 + 工具页，零依赖 */
const S = {
  step: 1,
  project: null,
  sections: [],
  references: [],
  searchResults: [],
  picks: new Set(),
  pendingFiles: [],
  es: null,
  outlineExtra: {},
};

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* ---------------- utils ---------------- */
function toast(msg, isErr = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast show' + (isErr ? ' err' : '');
  clearTimeout(t._tid);
  t._tid = setTimeout(() => (t.className = 'toast'), 2600);
}

async function api(path, { method = 'GET', body, raw = false } = {}) {
  const opt = { method, headers: {} };
  if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(path, opt);
  if (raw) return r;
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `请求失败 (${r.status})`);
  return j.data !== undefined ? j.data : j;
}

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtWords = (n) => (n >= 10000 ? (n / 10000).toFixed(1) + ' 万' : n);

/* ---------------- nav ---------------- */
function showStep(n) {
  S.step = n;
  $$('.panel').forEach((p) => p.classList.remove('active'));
  const map = { 1: '#step1', 2: '#step2', 3: '#step3', 4: '#step4' };
  $(map[n]).classList.add('active');
  $$('.step').forEach((el) => {
    const v = +el.dataset.step;
    el.classList.toggle('active', v === n);
    el.classList.toggle('done', v < n);
  });
  $$('#flowList li').forEach((li, i) => {
    li.classList.toggle('done', i + 1 < n);
    li.classList.toggle('cur', i + 1 === n);
  });
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function showPanel(id, navKey) {
  $$('.panel').forEach((p) => p.classList.remove('active'));
  $('#' + id).classList.add('active');
  $$('.topnav a').forEach((a) => a.classList.toggle('active', a.dataset.nav === navKey));
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

/* ---------------- segmented ---------------- */
function bindSeg(sel, onChange) {
  const root = $(sel);
  root.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    $$('button', root).forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    onChange && onChange(b.dataset.v);
  });
}
const segVal = (sel) => $(sel + ' button.on')?.dataset.v;

/* ---------------- config ---------------- */
async function loadConfig() {
  try {
    const c = await api('/api/config');
    $('#cfgBase').value = c.llm_base_url || '';
    $('#cfgModel').value = c.llm_model || '';
    $('#cfgMail').value = c.openalex_mailto || '';
    $('#cfgKey').value = '';
    $('#cfgKey').placeholder = c.has_key ? '已配置（留空不修改）' : 'sk-...';
    const dot = $('#statusDot');
    dot.className = 'status-dot ' + (c.llm_ready ? 'on' : 'off');
    $('#statusText').textContent = c.llm_ready ? `模型已连接 · ${c.llm_model}` : '离线引擎模式';
    $('#engineBadge').textContent = c.llm_ready ? `LLM · ${c.llm_model}` : '离线引擎';
    $('#engineBadge').className = 'badge ' + (c.llm_ready ? 'live' : 'off');
  } catch (e) {
    console.warn(e);
  }
}

/* ---------------- projects ---------------- */
async function loadProjects() {
  try {
    const list = await api('/api/projects');
    const box = $('#projectList');
    if (!list.length) {
      box.innerHTML = '<div class="mini" style="padding:6px 10px">暂无项目</div>';
      return;
    }
    box.innerHTML = list
      .slice(0, 8)
      .map(
        (p) => `<div class="proj-item" data-pid="${p.id}">
        <b>${esc(p.title).slice(0, 14)}</b>
        <span style="color:#94a3b8">${p.status === 'written' ? '✓' : '·'}</span></div>`
      )
      .join('');
    $$('.proj-item', box).forEach((el) =>
      el.addEventListener('click', () => openProject(el.dataset.pid))
    );
  } catch (e) {
    console.warn(e);
  }
}

async function openProject(pid) {
  try {
    const d = await api(`/api/projects/${pid}`);
    S.project = d.project;
    S.sections = d.sections;
    S.references = d.references;
    S.picks = new Set(d.references.filter((r) => r.selected).map((r) => r.id));
    $('#pTitle2').textContent = S.project.title;
    $('#pTitle3').textContent = S.project.title;
    renderSelectedRefs();
    renderOutline();
    renderDoc();
    refreshQuality();
    if (S.sections.some((s) => s.content)) showStep(4);
    else if (S.sections.length) showStep(3);
    else showStep(2);
    toast('已载入：' + S.project.title.slice(0, 20));
  } catch (e) {
    toast(e.message, true);
  }
}

/* ---------------- step1: create ---------------- */
async function createProject() {
  const title = $('#fTitle').value.trim();
  if (title.length < 2) {
    toast('请输入完整的文章标题', true);
    $('#fTitle').focus();
    return;
  }
  const payload = {
    title,
    material: $('#fMaterial').value.trim(),
    language: segVal('#segLang') || '中文',
    degree: segVal('#segDegree') || '本科',
    words: +segVal('#segWords') || 10000,
    want_chart: segVal('#segChart') === '1',
    school_template: $('#fTemplate').value.trim() || '通用',
    doc_type: $('.menu-item.active[data-doc]')?.dataset.doc || '毕业初稿',
    meta: { doc_fields: collectDocFields() },
  };
  try {
    $('#btnCreate').disabled = true;
    const p = await api('/api/projects', { method: 'POST', body: payload });
    S.project = p;
    S.pendingFiles = S.pendingFiles || [];
    if (S.pendingFiles.length) {
      const pend = S.pendingFiles.slice();
      S.pendingFiles = [];
      $('#uploadList').innerHTML = '';
      for (const f of pend) await uploadFile(f);
    }
    S.sections = [];
    S.references = [];
    S.picks = new Set();
    $('#pTitle2').textContent = p.title;
    $('#pTitle3').textContent = p.title;
    renderSelectedRefs();
    renderOutline();
    loadProjects();
    showStep(2);
    runSearch(true);
  } catch (e) {
    toast(e.message, true);
  } finally {
    $('#btnCreate').disabled = false;
  }
}

/* ---------------- upload ---------------- */
async function uploadFile(file) {
  if (!S.project) {
    S.pendingFiles = S.pendingFiles || [];
    S.pendingFiles.push(file);
    $('#uploadList').innerHTML +=
      `<div class="up-item">📎 <b>${esc(file.name)}</b> <span>${(file.size / 1024).toFixed(0)} KB · 创建文章后自动解析</span></div>`;
    toast('已添加，创建文章后自动解析');
    return;
  }
  const fd = new FormData();
  fd.append('file', file);
  try {
    toast('解析中…');
    const r = await fetch(`/api/projects/${S.project.id}/upload`, { method: 'POST', body: fd });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || '上传失败');
    const d = j.data;
    $('#uploadList').innerHTML +=
      `<div class="up-item">📎 <b>${esc(d.filename)}</b> <span>${(d.size / 1024).toFixed(0)} KB · 提取 ${d.chars} 字</span></div>`;
    toast('已解析并并入素材（' + d.chars + ' 字）');
  } catch (e) {
    toast(e.message, true);
  }
}

/* ---------------- step2: refs ---------------- */
async function runSearch(first = false) {
  const q = $('#qRef').value.trim() || S.project?.title || '';
  if (!q) return;
  const lang = segVal('#segRefLang') || 'en';
  const yfEl = $('#qYearFrom');
  const ytEl = $('#qYearTo');
  const kdEl = $('#selKind');
  const yf = yfEl ? parseInt(yfEl.value, 10) || 0 : 0;
  const yt = ytEl ? parseInt(ytEl.value, 10) || 0 : 0;
  const body = { query: q, limit: 20, lang };
  if (yf) body.year_from = yf;
  if (yt) body.year_to = yt;
  if (kdEl && kdEl.value) body.kind = kdEl.value;
  $('#refResults').innerHTML = '<div class="empty">检索中…</div>';
  try {
    const d = await api('/api/search', { method: 'POST', body });
    S.searchResults = d.items || [];
    $('#recCount').textContent = `共 ${d.count} 篇 · 可滚动`;
    renderResults();
  } catch (e) {
    $('#refResults').innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderResults() {
  const box = $('#refResults');
  if (!S.searchResults.length) {
    box.innerHTML = '<div class="empty">没有检索到结果，换个关键词试试</div>';
    return;
  }
  box.innerHTML = S.searchResults
    .map((r, i) => {
      const picked = S.references.some((x) => x.title === r.title);
      return `<div class="ref-item ${picked ? 'picked' : ''}" data-i="${i}">
      <div class="ref-idx">${i + 1}</div>
      <div class="ref-body">
        <div class="ref-title">${esc(r.title)}</div>
        <div class="ref-meta">
          <span class="tag">${esc(r.kind)}</span>
          <span class="tag ${r.lang === 'en' ? 'en' : ''}">${r.lang === 'en' ? 'EN' : '中文'}</span>
          <span class="tag src">${esc(r.origin)}</span>
          <span>${esc(r.authors || '佚名')}</span>
          <span>${esc(r.source || '')}</span>
          <span>${esc(r.year || '')}</span>
          ${r.doi ? `<span>DOI: ${esc(r.doi)}</span>` : ''}
        </div>
        ${r.abstract ? `<div class="ref-abs">${esc(r.abstract)}</div>` : ''}
      </div>
      <button class="btn ${picked ? 'ghost' : 'primary'} sm" data-add="${i}">${picked ? '✓ 已加' : '＋ 添加'}</button>
    </div>`;
    })
    .join('');

  $$('[data-add]', box).forEach((b) =>
    b.addEventListener('click', async () => {
      const r = S.searchResults[+b.dataset.add];
      if (S.references.some((x) => x.title === r.title)) return toast('已在清单中');
      try {
        const added = await api(`/api/projects/${S.project.id}/references`, {
          method: 'POST',
          body: { items: [r] },
        });
        S.references.push(...added);
        S.picks.add(added[0].id);
        renderResults();
        renderSelectedRefs();
        toast('已添加 1 篇文献');
      } catch (e) {
        toast(e.message, true);
      }
    })
  );
}

function renderSelectedRefs() {
  const box = $('#selectedRefs');
  const sel = S.references.filter((r) => S.picks.has(r.id));
  $('#selCount').textContent = sel.length;
  if (!sel.length) {
    box.innerHTML = '<div class="empty">还没有选择文献，右侧推荐列表点「添加」</div>';
    return;
  }
  box.innerHTML = sel
    .map(
      (r, i) => `<div class="ref-item picked" data-rid="${r.id}">
      <div class="ref-idx">${i + 1}</div>
      <div class="ref-body">
        <div class="ref-title">${esc(r.title)}</div>
        <div class="ref-meta">
          <span class="tag">${esc(r.kind)}</span>
          <span>${esc(r.authors || '佚名')}</span>
          <span>${esc(r.year || '')}</span>
        </div>
      </div>
      <button class="btn ghost sm" data-rm="${r.id}">移除</button>
    </div>`
    )
    .join('');
  $$('[data-rm]', box).forEach((b) =>
    b.addEventListener('click', async () => {
      const rid = b.dataset.rm;
      try {
        await api(`/api/references/${rid}`, { method: 'DELETE' });
        S.references = S.references.filter((x) => x.id !== rid);
        S.picks.delete(rid);
        renderSelectedRefs();
        renderResults();
      } catch (e) {
        toast(e.message, true);
      }
    })
  );
}

/* ---------------- step3: outline ---------------- */
async function genOutline() {
  if (!S.project) return toast('请先创建文章', true);
  const box = $('#outlineList');
  box.innerHTML = '<div class="empty">AI 正在设计大纲…</div>';
  try {
    const secs = await api(`/api/projects/${S.project.id}/outline`, { method: 'POST', body: {} });
    S.sections = secs;
    renderOutline();
    toast('大纲已生成，可手动调整');
  } catch (e) {
    box.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderOutline() {
  const box = $('#outlineList');
  if (!S.sections.length) {
    box.innerHTML = '<div class="empty">还没有大纲，点「AI 推荐大纲 → 智能生成大纲」</div>';
    $('#outlineSum').textContent = '';
    return;
  }
  box.innerHTML = S.sections
    .map(
      (s, i) => `<div class="ol-row ${s.level === 2 ? 'lv2' : ''}" data-i="${i}">
      <input class="ol-h" value="${esc(s.heading)}" data-h="${i}" />
      <input class="ol-w" type="number" min="100" max="2000" step="50" value="${s.target_words}" data-w="${i}" />
      <div class="ol-ic">
        <button data-ic="chart" data-i="${i}" title="图表">📊</button>
        <button data-ic="formula" data-i="${i}" title="公式">∑</button>
        <button data-ic="code" data-i="${i}" title="代码">&lt;/&gt;</button>
      </div>
      <button class="ol-del" data-del="${i}" title="删除">✕</button>
    </div>`
    )
    .join('');

  const sum = S.sections.reduce((a, s) => a + (+s.target_words || 0), 0);
  $('#outlineSum').textContent = `共 ${S.sections.length} 节 · 目标总字数 ${sum} 字`;

  $$('[data-h]', box).forEach((el) =>
    el.addEventListener('change', () => {
      S.sections[+el.dataset.h].heading = el.value;
    })
  );
  $$('[data-w]', box).forEach((el) =>
    el.addEventListener('change', () => {
      S.sections[+el.dataset.w].target_words = Math.max(100, Math.min(2000, +el.value || 500));
      renderOutline();
    })
  );
  $$('[data-del]', box).forEach((el) =>
    el.addEventListener('click', () => {
      S.sections.splice(+el.dataset.del, 1);
      renderOutline();
    })
  );
  $$('[data-ic]', box).forEach((el) =>
    el.addEventListener('click', () => {
      el.classList.toggle('on');
    })
  );
}

async function saveOutline() {
  const outline = S.sections.map((s) => ({
    level: s.level,
    heading: s.heading,
    target_words: s.target_words,
    words: s.target_words,
    content: s.content || '',
    status: s.status || 'pending',
  }));
  const secs = await api(`/api/projects/${S.project.id}/outline`, { method: 'PUT', body: { outline } });
  S.sections = secs;
}

/* ---------------- step4: generate ---------------- */
function logLine(msg, cls = '') {
  const box = $('#genLog');
  const d = document.createElement('div');
  d.className = cls;
  d.textContent = msg;
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
}

function stopGen() {
  if (S.es) {
    S.es.close();
    S.es = null;
    logLine('⏹ 已停止', 'warn');
  }
}

function startGen(rewrite = false) {
  if (!S.project) return toast('请先创建文章', true);
  if (!S.sections.length) return toast('请先生成大纲', true);
  if (S.es) S.es.close();
  $('#genLog').innerHTML = '';
  $('#genBar').style.width = '0%';
  $('#genPct').textContent = '0%';
  logLine('▶ 开始生成：' + S.project.title, 'ok');
  logLine('模型：' + ($('#engineBadge').textContent || '离线引擎'), 'dim');

  const url = `/api/projects/${S.project.id}/generate/stream?rewrite=${rewrite ? 1 : 0}`;
  const es = new EventSource(url);
  S.es = es;

  es.addEventListener('start', (e) => {
    const d = JSON.parse(e.data);
    logLine(`共 ${d.total} 节待生成 · ${d.llm ? 'LLM 模式' : '离线引擎'}`, 'dim');
  });

  es.addEventListener('section_start', (e) => {
    const d = JSON.parse(e.data);
    logLine(`✎ 正在写：${d.heading}`);
    const sec = S.sections.find((s) => s.id === d.id);
    if (sec) {
      sec.heading = d.heading;
      S.outlineExtra[d.id] = true;
    }
  });

  es.addEventListener('section_done', (e) => {
    const d = JSON.parse(e.data);
    const sec = S.sections.find((s) => s.id === d.id);
    if (sec) {
      sec.content = d.content;
      sec.status = 'done';
      sec.words = d.words;
      sec.chart = d.chart;
      sec.table = d.table;
    }
    logLine(`✓ ${d.heading} — ${d.words} 字${d.chart ? ' · 配图 1' : ''}${d.table ? ' · 配表 1' : ''}`, 'ok');
    $('#genBar').style.width = d.progress + '%';
    $('#genPct').textContent = d.progress + '%';
    renderDoc();
  });

  es.addEventListener('abstract', (e) => {
    const d = JSON.parse(e.data);
    S.abstract = d;
    logLine('✓ 摘要与关键词已生成', 'ok');
    renderDoc();
    refreshQuality();
  });

  es.addEventListener('done', () => {
    logLine('🎉 全文生成完成', 'ok');
    $('#genBar').style.width = '100%';
    $('#genPct').textContent = '100%';
    es.close();
    S.es = null;
    refreshQuality();
    loadProjects();
  });

  es.onerror = () => {
    logLine('⚠ 连接中断（生成可能仍在服务端继续，可刷新页面查看）', 'warn');
    es.close();
    S.es = null;
  };
}

/* ---------------- preview ---------------- */
function renderDoc() {
  const box = $('#docPreview');
  const done = S.sections.filter((s) => s.content);
  if (!done.length) {
    box.innerHTML = '<div class="empty">正文尚未生成</div>';
    return;
  }
  let html = '';
  if (S.abstract) {
    html += `<div class="doc-head"><h1>${esc(S.project.title)}</h1></div>
      <div class="doc-sec"><h3>摘要</h3><p>${esc(S.abstract.abstract_zh || '')}</p>
      <p><b>关键词：</b>${esc(S.abstract.keywords_zh || '')}</p></div>`;
  }
  S.sections.forEach((s, i) => {
    if (!s.content) return;
    const tag = s.level === 2 ? 'h3' : 'h2';
    const body = s.content
      .split('\n')
      .filter((p) => p.trim())
      .map((p) => `<p>${esc(p).replace(/\[(\d+(?:[,\-]\d+)*)\]/g, '<sup>[$1]</sup>')}</p>`)
      .join('');
    let extra = '';
    if (s.chart) {
      extra += `<div style="text-align:center"><img src="/api/charts/${s.chart.path.split(/[\\/]/).pop()}" alt=""/></div>
        <div class="cap">${esc(s.chart.caption)}</div>`;
    }
    if (s.table) {
      extra += `<div class="cap">${esc(s.table.caption)}</div><table><thead><tr>${s.table.header
        .map((h) => `<th>${esc(h)}</th>`)
        .join('')}</tr></thead><tbody>${s.table.rows
        .map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`)
        .join('')}</tbody></table>`;
    }
    html += `<div class="doc-sec"><${tag}>${esc(s.heading)}</${tag}>${body}${extra}</div>`;
  });
  box.innerHTML = html;
}

async function refreshQuality() {
  if (!S.project) return;
  try {
    const r = await api(`/api/projects/${S.project.id}/report`);
    const a = r.aigc || {};
    const cls = (v, lo, hi) => (v < lo ? 'q-low' : v < hi ? 'q-mid' : 'q-high');
    $('#qualityPanel').innerHTML = `
      <div class="q-row"><span>总字数</span><b>${r.total_words} / ${r.target_words}</b></div>
      <div class="q-bar"><i style="width:${Math.min(100, r.completion)}%;background:#2563eb"></i></div>
      <div class="q-row"><span>完成度</span><b>${r.completion}%</b></div>
      <div class="q-row"><span>参考文献</span><b>${r.reference_count} 篇（引用 ${r.cited_count}）</b></div>
      <div class="q-row"><span>AIGC 倾向</span><b class="${cls(a.score, 30, 60)}">${a.score} · ${a.level}</b></div>
      <div class="q-bar"><i style="width:${a.score}%;background:${a.score < 30 ? '#10b981' : a.score < 60 ? '#f59e0b' : '#ef4444'}"></i></div>
      <div class="q-row"><span>词汇丰富度</span><b>${r.diversity}%</b></div>
      ${r.short_sections?.length ? `<div class="q-row" style="color:#b45309"><span>偏短章节</span><b>${r.short_sections.length} 节</b></div>` : ''}
      ${r.bad_citations?.length ? `<div class="q-row q-high"><span>越界引用</span><b>${r.bad_citations.join(',')}</b></div>` : ''}
      ${a.suggestions?.length ? `<div class="mini" style="padding:6px 4px">建议：<br>${a.suggestions.map((s) => '· ' + esc(s)).join('<br>')}</div>` : ''}
    `;
  } catch (e) {
    console.warn(e);
  }
}

async function exportDocx() {
  if (!S.project) return toast('请先创建文章', true);
  try {
    $('#btnExport').disabled = true;
    toast('正在排版导出…');
    await saveOutline().catch(() => {});
    const r = await api(`/api/projects/${S.project.id}/export`, {
      method: 'POST',
      body: { school_template: $('#fTemplate').value.trim() || '通用' },
    });
    const a = $('#btnDownload');
    a.href = r.download;
    a.style.display = 'inline-flex';
    a.click();
    toast(`导出成功 · ${r.words} 字 · 文献 ${r.refs} 篇`);
  } catch (e) {
    toast(e.message, true);
  } finally {
    $('#btnExport').disabled = false;
  }
}

/* ---------------- 多智能体流水线 ---------------- */
const AGENTS = [
  { key: 'planner', name: '选题分析师', duty: '判定学科属性与研究范式', emoji: '🧭' },
  { key: 'librarian', name: '文献馆员', duty: '生成检索式、筛选真实文献', emoji: '📚' },
  { key: 'data', name: '数据工程师', duty: '抓取真实统计数据', emoji: '📊' },
  { key: 'architect', name: '结构架构师', duty: '产出章节树与字数分配', emoji: '🏗' },
  { key: 'writer', name: '章节撰稿人', duty: '逐节独立写作', emoji: '✍' },
  { key: 'formula', name: '公式代码编辑', duty: '配公式与代码', emoji: '∑' },
  { key: 'reviewer', name: '审稿人', duty: '查字数/引用/重复并返修', emoji: '🔍' },
  { key: 'polisher', name: '润色编辑', duty: '去重与统一术语', emoji: '✨' },
];

function renderAgentGrid(status = {}) {
  const box = $('#agentGrid');
  if (!box) return;
  box.innerHTML = AGENTS.map((a) => {
    const st = status[a.key] || {};
    return `<div class="agent-card ${st.cls || ''}" data-role="${a.key}">
      <div class="ag-top"><span class="ag-emoji">${a.emoji}</span>
        <span class="ag-name">${a.name}</span></div>
      <div class="ag-duty">${a.duty}</div>
      <div class="ag-status">${st.text || '等待中'}</div>
    </div>`;
  }).join('');
}

function setAgentState(role, cls, text) {
  const el = document.querySelector(`.agent-card[data-role="${role}"]`);
  if (!el) return;
  el.className = 'agent-card ' + cls;
  const s = el.querySelector('.ag-status');
  if (s) s.textContent = text || '';
}

function pipeLog(msg, cls = '') {
  const box = $('#pipeLog');
  if (!box) return;
  const d = document.createElement('div');
  d.className = cls;
  d.textContent = msg;
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
}

function startPipeline() {
  if (!S.project) return toast('请先创建文章', true);
  if (S.pipeES) S.pipeES.close();
  renderAgentGrid();
  $('#pipeLog').innerHTML = '';
  $('#pipeBadge').textContent = '运行中';
  $('#pipeBadge').className = 'badge live';
  pipeLog('▶ 多智能体流水线启动：' + S.project.title, 'ok');

  const es = new EventSource(`/api/projects/${S.project.id}/pipeline/stream`);
  S.pipeES = es;
  let doneCnt = 0;

  es.addEventListener('start', (e) => {
    const d = JSON.parse(e.data);
    pipeLog(`共 ${d.roles.length} 个角色 · ${d.llm ? '大模型' : '本地专家'}模式`, 'dim');
  });

  es.addEventListener('stage', (e) => {
    const d = JSON.parse(e.data);
    if (d.status === 'start') {
      setAgentState(d.role, 'running', d.message);
      pipeLog(`▶ ${d.role}: ${d.message}`);
      if (d.role === 'writer') doneCnt = 0;
    } else if (d.status === 'done') {
      setAgentState(d.role, 'done', d.message);
      pipeLog(`✓ ${d.role}: ${d.message}`, 'ok');
      if (d.role === 'writer') {
        doneCnt++;
      }
    }
  });

  es.addEventListener('pipeline_done', (e) => {
    const d = JSON.parse(e.data);
    pipeLog(`🎉 流水线完成：${d.words} 字 · 文献 ${d.refs} 篇 · 图 ${d.figures} 表 ${d.tables} 式 ${d.formulas} 码 ${d.codes}`, 'ok');
    $('#pipeBadge').textContent = '已完成';
    $('#pipeBadge').className = 'badge live';
    $('#genBar').style.width = '100%';
    $('#genPct').textContent = '100%';
    es.close();
    S.pipeES = null;
    if (d.abstract) S.abstract = d.abstract;
    reloadSections().then(() => {
      renderDoc();
      refreshQuality();
    });
  });

  es.addEventListener('pipeline_error', (e) => {
    const d = JSON.parse(e.data);
    pipeLog('✗ 流水线出错：' + d.message, 'warn');
    es.close();
    S.pipeES = null;
  });

  es.onerror = () => {
    pipeLog('⚠ 连接中断', 'warn');
    es.close();
    S.pipeES = null;
  };
}

async function reloadSections() {
  if (!S.project) return;
  const d = await api(`/api/projects/${S.project.id}`);
  S.sections = d.sections.map((s) => ({ ...s, words: s.target_words }));
  S.references = d.references;
  S.abstract = (d.project.meta || {}).abstract || S.abstract;
}

async function showPrompts() {
  if (!S.project) return toast('请先创建文章', true);
  try {
    const d = await api(`/api/projects/${S.project.id}/prompts`);
    const keys = Object.keys(d).filter((k) => k !== 'note');
    const labels = {
      planner: '选题分析师', architect: '结构架构师', librarian: '文献馆员',
      writer_example: '章节撰稿人（示例）', formula_example: '公式代码编辑',
    };
    $('#promptPanel').classList.remove('hidden');
    $('#promptTabs').innerHTML = keys
      .map((k, i) => `<button data-k="${k}" class="${i === 0 ? 'on' : ''}">${labels[k] || k}</button>`)
      .join('');
    $('#promptBox').textContent = d[keys[0]];
    $$('#promptTabs button').forEach((b) =>
      b.addEventListener('click', () => {
        $$('#promptTabs button').forEach((x) => x.classList.remove('on'));
        b.classList.add('on');
        $('#promptBox').textContent = d[b.dataset.k];
      })
    );
    toast('提示词按当前输入实时生成');
  } catch (e) {
    toast(e.message, true);
  }
}

/* ---------------- 工具 ---------------- */
async function doRewrite() {
  const text = $('#rwIn').value.trim();
  if (text.length < 20) return toast('文本太短', true);
  try {
    $('#btnRewrite').disabled = true;
    const r = await api('/api/tools/rewrite', {
      method: 'POST',
      body: { text, strength: +$('#rwStrength').value, mode: $('#rwMode').value },
    });
    $('#rwOut').value = r.text;
    $('#rwStats').innerHTML = `原 ${r.before} 字 → 现 ${r.after} 字 · 重合度约 <b>${r.similarity}%</b>`;
    toast('改写完成');
  } catch (e) {
    toast(e.message, true);
  } finally {
    $('#btnRewrite').disabled = false;
  }
}

async function doDetect() {
  const text = $('#dtIn').value.trim();
  if (text.length < 40) return toast('至少 40 字', true);
  try {
    const r = await api('/api/tools/aigc', { method: 'POST', body: { text } });
    const color = r.score < 30 ? '#10b981' : r.score < 60 ? '#f59e0b' : '#ef4444';
    $('#dtResult').innerHTML = `
      <div style="margin-top:18px;display:flex;align-items:center;gap:18px">
        <div style="font-size:38px;font-weight:800;color:${color}">${r.score}</div>
        <div><div style="font-weight:700">AIGC 倾向：${r.level}</div>
        <div class="mini">满分 100，越低越像人工写作</div></div>
      </div>
      <div class="q-bar" style="margin-top:10px"><i style="width:${r.score}%;background:${color}"></i></div>
      ${r.hits.length ? `<div class="mt"><b>命中特征</b><div class="ref-list compact" style="margin-top:8px">${r.hits
        .map((h) => `<div class="q-row"><span>${esc(h.pattern)}</span><b>${h.count || '—'}</b></div>`)
        .join('')}</div></div>` : ''}
      ${r.suggestions.length ? `<div class="mt"><b>改进建议</b><ul style="margin:8px 0 0 18px;padding:0">${r.suggestions
        .map((s) => `<li>${esc(s)}</li>`)
        .join('')}</ul></div>` : ''}
    `;
  } catch (e) {
    toast(e.message, true);
  }
}

/* ---------------- help texts ---------------- */
const HELP = [
  `<h4>填写基础信息</h4><p>选择学历层次（本科/硕士/博士）与学校模板，确保格式规范符合要求。必须输入完整的文章标题，标题将影响整体写作方向。</p>
   <h4>真实文献引用 / 学校模板</h4><p>系统文献来自 OpenAlex 与 Crossref 两大开放学术库，条条可核验、带 DOI。可按中英文分组检索，也可粘贴自己的参考文献清单一键解析。</p>
   <h4>版本介绍</h4><p>基础版：全文生成 + 标准排版。Pro：边写边降重 + AIGC 检测 + 图表自动配。Max：无限改写 + 学校模板库。</p>`,
  `<h4>四步流程</h4><p>1 主题设置 → 2 选文献 → 3 定大纲 → 4 生成下载。每一步都可回退修改，付款前不限次调整。</p>
   <h4>字数与深度</h4><p>本科 1 万字、硕士 2.5 万字、博士 4.5 万字为推荐值；字数直接决定章节数与小节篇幅。</p>
   <h4>图表公式</h4><p>开启后系统按章节语义自动匹配折线/柱状/饼图/散点，并生成三线表；导出时图文随正文排版。</p>`,
  `<h4>生成的字数不够？</h4><p>在大纲页把目标字数调高，点「重新生成」；或对单节使用「重写本节」。</p>
   <h4>文献能不能用？</h4><p>推荐文献均为真实可查条目，建议按选题相关性二次筛选，剔除明显不相关的条目。</p>
   <h4>怎么降 AIGC？</h4><p>用「边写边降重」生成，或在工具页对全文做一次改写，强度 0.6–0.8 之间效果与可读性平衡最好。</p>`,
];

/* ---------------- bind ---------------- */
function bind() {
  bindSeg('#segLang');
  bindSeg('#segDegree');
  bindSeg('#segWords');
  bindSeg('#segChart');
  bindSeg('#segRefLang');

  $('#btnCreate').addEventListener('click', createProject);
  $('#btnSettings').addEventListener('click', () => $('#modalSettings').classList.remove('hidden'));
  $('#btnCloseSettings').addEventListener('click', () => $('#modalSettings').classList.add('hidden'));
  $('#btnSaveCfg').addEventListener('click', async () => {
    const patch = {
      llm_base_url: $('#cfgBase').value.trim(),
      llm_model: $('#cfgModel').value.trim() || 'deepseek-chat',
      openalex_mailto: $('#cfgMail').value.trim(),
    };
    if ($('#cfgKey').value.trim()) patch.llm_api_key = $('#cfgKey').value.trim();
    try {
      await api('/api/config', { method: 'POST', body: patch });
      await loadConfig();
      $('#cfgTip').textContent = '已保存';
      toast('配置已保存');
    } catch (e) {
      toast(e.message, true);
    }
  });

  // dropzone
  const dz = $('#dropzone');
  dz.addEventListener('click', () => $('#fileInput').click());
  $('#fileInput').addEventListener('change', (e) => e.target.files[0] && uploadFile(e.target.files[0]));
  ['dragover', 'dragenter'].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.add('over');
    })
  );
  ['dragleave', 'drop'].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.remove('over');
    })
  );
  dz.addEventListener('drop', (e) => {
    const f = e.dataTransfer.files[0];
    if (f) uploadFile(f);
  });

  // step2
  $('#btnSearchRef').addEventListener('click', () => runSearch());
  $('#qRef').addEventListener('keydown', (e) => e.key === 'Enter' && runSearch());
  $('#btnAddEn').addEventListener('click', () => {
    $('#segRefLang').querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.v === 'en'));
    runSearch();
  });
  $('#btnCollapse').addEventListener('click', () => $('#recPanel').classList.toggle('hidden'));
  $('#modeCustom').addEventListener('click', () => {
    $('#modeCustom').classList.add('on');
    $('#modeRecommend').classList.remove('on');
    $('#customPanel').classList.remove('hidden');
    $('#recPanel').classList.add('hidden');
    $('#modeRecommend').querySelector('.chk')?.remove();
    if (!$('#modeCustom').querySelector('.chk')) {
      const s = document.createElement('span');
      s.className = 'chk';
      s.textContent = '✓ 已选择';
      $('#modeCustom').appendChild(s);
    }
  });
  $('#modeRecommend').addEventListener('click', () => {
    $('#modeRecommend').classList.add('on');
    $('#modeCustom').classList.remove('on');
    $('#customPanel').classList.add('hidden');
    $('#recPanel').classList.remove('hidden');
    $('#modeCustom').querySelector('.chk')?.remove();
    if (!$('#modeRecommend').querySelector('.chk')) {
      const s = document.createElement('span');
      s.className = 'chk';
      s.textContent = '✓ 已选择';
      $('#modeRecommend').appendChild(s);
    }
  });
  $('#btnPasteRefs').addEventListener('click', async () => {
    const text = $('#pasteRefs').value.trim();
    if (!text) return toast('请粘贴参考文献', true);
    try {
      const added = await api(`/api/projects/${S.project.id}/references/paste`, {
        method: 'POST',
        body: { text },
      });
      S.references.push(...added);
      added.forEach((r) => S.picks.add(r.id));
      renderSelectedRefs();
      toast(`解析并加入 ${added.length} 条`);
      $('#pasteRefs').value = '';
    } catch (e) {
      toast(e.message, true);
    }
  });

  // 知网 / 馆藏检索结果导入
  const tabPaste = $('#tabPaste');
  const tabCnki = $('#tabCnki');
  if (tabPaste && tabCnki) {
    tabPaste.addEventListener('click', () => {
      tabPaste.classList.add('on'); tabCnki.classList.remove('on');
      $('#pasteBox').classList.remove('hidden'); $('#cnkiBox').classList.add('hidden');
    });
    tabCnki.addEventListener('click', () => {
      tabCnki.classList.add('on'); tabPaste.classList.remove('on');
      $('#cnkiBox').classList.remove('hidden'); $('#pasteBox').classList.add('hidden');
    });
  }
  const btnCnki = $('#btnImportCnki');
  if (btnCnki) {
    btnCnki.addEventListener('click', async () => {
      const text = ($('#cnkiText').value || '').trim();
      if (!text) return toast('请粘贴检索结果', true);
      if (!S.project) return toast('请先创建文章', true);
      try {
        const r = await api(`/api/projects/${S.project.id}/references/cnki`, {
          method: 'POST', body: { text },
        });
        S.references.push(...r.items);
        r.items.forEach((x) => S.picks.add(x.id));
        renderSelectedRefs();
        $('#cnkiTip').textContent = `已入库 ${r.added} 条`;
        $('#cnkiText').value = '';
        toast(`导入 ${r.added} 条真实题录`);
      } catch (e) {
        toast(e.message, true);
      }
    });
  }
  $('#btnManualRef').addEventListener('click', async () => {
    const t = prompt('文献标题：');
    if (!t) return;
    const a = prompt('作者（可空）：') || '';
    const y = prompt('年份（可空）：') || '';
    try {
      const r = await api(`/api/projects/${S.project.id}/references/custom`, {
        method: 'POST',
        body: { title: t, authors: a, year: y },
      });
      S.references.push(r);
      S.picks.add(r.id);
      renderSelectedRefs();
    } catch (e) {
      toast(e.message, true);
    }
  });
  $('#btnClearSel').addEventListener('click', async () => {
    for (const r of S.references) {
      await api(`/api/references/${r.id}`, { method: 'DELETE' }).catch(() => {});
    }
    S.references = [];
    S.picks = new Set();
    renderSelectedRefs();
    renderResults();
  });
  $('#btnBack1').addEventListener('click', () => showStep(1));
  $('#btnEditTitle').addEventListener('click', () => showStep(1));
  $('#btnToOutline').addEventListener('click', () => {
    if (!S.references.filter((r) => S.picks.has(r.id)).length) {
      if (!confirm('还没有选择文献，直接影响引用质量。仍要继续吗？')) return;
    }
    showStep(3);
    if (!S.sections.length) genOutline();
  });

  // step3
  $('#lnkGenOutline').addEventListener('click', genOutline);
  $('#btnRegenOutline').addEventListener('click', genOutline);
  $('#modeAiOutline').addEventListener('click', () => {
    $('#modeAiOutline').classList.add('on');
    $('#modeOwnOutline').classList.remove('on');
    $('#ownOutlineBox').classList.add('hidden');
  });
  $('#modeOwnOutline').addEventListener('click', () => {
    $('#modeOwnOutline').classList.add('on');
    $('#modeAiOutline').classList.remove('on');
    $('#ownOutlineBox').classList.remove('hidden');
  });
  $('#btnParseOutline').addEventListener('click', async () => {
    const text = $('#ownOutline').value.trim();
    if (!text) return toast('请粘贴提纲', true);
    try {
      const secs = await api(`/api/projects/${S.project.id}/outline/ai`, { method: 'POST', body: { text } });
      S.sections = secs;
      renderOutline();
      toast('已解析为大纲');
    } catch (e) {
      toast(e.message, true);
    }
  });
  $('#btnAddNode').addEventListener('click', () => {
    S.sections.push({ id: 'tmp' + Date.now(), level: 1, heading: '新章节', target_words: 800, content: '' });
    renderOutline();
  });
  $('#btnBack2').addEventListener('click', () => showStep(2));
  $('#btnToPreview').addEventListener('click', async () => {
    try {
      await saveOutline();
    } catch (e) {
      return toast(e.message, true);
    }
    showStep(4);
    renderDoc();
  });

  // step4
  const btnPipe = $('#btnPipeline');
  if (btnPipe) btnPipe.addEventListener('click', startPipeline);
  const btnShowP = $('#btnShowPrompts');
  if (btnShowP) btnShowP.addEventListener('click', showPrompts);
  const btnGen = $('#btnGenerate');
  if (btnGen) btnGen.addEventListener('click', () => startGen(false));
  $('#btnRewriteGen').addEventListener('click', () => startGen(true));
  $('#btnStop').addEventListener('click', () => {
    stopGen();
    if (S.pipeES) { S.pipeES.close(); S.pipeES = null; }
  });
  $('#btnExport').addEventListener('click', exportDocx);
  $('#btnReport').addEventListener('click', refreshQuality);
  $('#btnBack3').addEventListener('click', () => showStep(3));

  // tools
  $('#btnRewrite').addEventListener('click', doRewrite);
  $('#rwStrength').addEventListener('input', (e) => ($('#rwStrengthV').textContent = (+e.target.value).toFixed(2)));
  $('#btnDetect').addEventListener('click', doDetect);
  $('#btnSurvey').addEventListener('click', doSurvey);
  $('#btnFormat').addEventListener('click', doFormat);
  $('#btnData').addEventListener('click', doData);
  $('#btnPlot').addEventListener('click', doPlot);
  $('#btnPpt').addEventListener('click', doPpt);
  const bindCsv = (fid, tid) => {
    const el = $(fid);
    if (!el) return;
    el.addEventListener('change', () => {
      const f = el.files && el.files[0];
      if (f) f.text().then((t) => { $(tid).value = t; });
    });
  };
  bindCsv('#daFile', '#daCsv');
  bindCsv('#plFile', '#plCsv');

  // sidebar nav
  $$('.menu-item').forEach((el) =>
    el.addEventListener('click', (e) => {
      e.preventDefault();
      const doc = el.dataset.doc;
      const tool = el.dataset.tool;
      if (tool === 'reduce') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolReduce', 'reduce');
      } else if (tool === 'detect') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolDetect', 'detect');
      } else if (tool === 'survey') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolSurvey', 'survey');
      } else if (tool === 'format') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolFormat', 'format');
      } else if (tool === 'data') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolData', 'data');
      } else if (tool === 'plot') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolPlot', 'plot');
      } else if (tool === 'ppt') {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showPanel('toolPpt', 'ppt');
      } else if (doc) {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        showStep(1);
        $('#createTip').textContent = `当前文体：${doc}`;
        renderDocFields();
        $$('.topnav a').forEach((a) => a.classList.toggle('active', a.dataset.nav === 'writer'));
      } else {
        $$('.menu-item').forEach((x) => x.classList.remove('active'));
        el.classList.add('active');
        $('#miscTitle').textContent = el.textContent.replace('🔥', '').trim();
        $('#miscBody').textContent =
          '该模块已预留接口：可在 app/main.py 中按同样的路由模式扩展，前端只需在此处挂载页面。';
        showPanel('toolMisc', tool);
      }
    })
  );

  $$('.topnav a').forEach((a) =>
    a.addEventListener('click', (e) => {
      e.preventDefault();
      $$('.topnav a').forEach((x) => x.classList.remove('active'));
      a.classList.add('active');
      const k = a.dataset.nav;
      if (k === 'reduce') showPanel('toolReduce', 'reduce');
      else if (k === 'detect') showPanel('toolDetect', 'detect');
      else if (k === 'writer') showStep(S.step);
      else if (k === 'outline') showPanel('toolFormat', 'outline');
      else if (k === 'ppt') showPanel('toolPpt', 'ppt');
      else if (k === 'plot') showPanel('toolPlot', 'plot');
      else {
        $('#miscTitle').textContent = a.textContent;
        $('#miscBody').textContent = '该模块尚未实现。';
        showPanel('toolMisc', k);
      }
    })
  );

  // help tabs
  $$('#helpTabs button').forEach((b) =>
    b.addEventListener('click', () => {
      $$('#helpTabs button').forEach((x) => x.classList.remove('on'));
      b.classList.add('on');
      $('#helpBody').innerHTML = HELP[+b.dataset.t];
    })
  );
  $('#helpBody').innerHTML = HELP[0];

  $('#btnTutorial').addEventListener('click', () => {
    alert(
      '1. 输入标题与素材 → 创建项目\n2. 搜索真实文献 → 添加到清单（建议 10-30 篇）\n3. 生成/编辑大纲 → 确认字数\n4. 开始生成全文 → 边写边降重可选\n5. 导出 Word → 下载\n\n工具页可单独做降重与 AIGC 检测。'
    );
  });

  $('#orderSearch').addEventListener('keydown', async (e) => {
    if (e.key !== 'Enter') return;
    const v = e.target.value.trim();
    if (!v) return;
    try {
      await openProject(v);
    } catch {
      toast('未找到该项目', true);
    }
  });
}

/* ---------------- 文种档案（文种专属输入字段） ---------------- */
async function loadDocProfiles() {
  try {
    S.docProfiles = await api('/api/docprofiles');
  } catch { S.docProfiles = {}; }
}

function renderDocFields() {
  const box = $('#docExtra');
  if (!box) return;
  const doc = $('.menu-item.active[data-doc]')?.dataset.doc || '毕业初稿';
  const prof = (S.docProfiles || {})[doc];
  if (!prof || !prof.fields || !prof.fields.length) {
    box.innerHTML = '';
    return;
  }
  box.innerHTML = `<label class="field-label">${esc(doc)}专属信息 <span class="note">${esc(prof.desc || '')}</span></label>` +
    prof.fields.map((f) => {
      const id = `df_${f.key}`;
      const ph = esc(f.placeholder || '');
      return `<div style="margin-top:8px"><label class="field-label">${esc(f.label)}</label>` +
        (f.multiline
          ? `<textarea id="${id}" class="textarea" rows="2" placeholder="${ph}"></textarea>`
          : `<input id="${id}" class="input" placeholder="${ph}" />`) + '</div>';
    }).join('');
}

function collectDocFields() {
  const out = {};
  $$('#docExtra [id^="df_"]').forEach((el) => {
    out[el.id.slice(3)] = el.value.trim();
  });
  return out;
}

/* ---------------- 格式排版 ---------------- */
async function doFormat() {
  const title = $('#fmTitle').value.trim();
  if (!title) return toast('请填写标题', true);
  const body = $('#fmBody').value;
  if (!body.trim() && !$('#fmAbstract').value.trim()) return toast('请填写正文或摘要', true);
  try {
    const r = await api('/api/tools/format', {
      method: 'POST',
      body: {
        title, body,
        template: $('#fmTemplate').value.trim() || '通用',
        authors: $('#fmAuthors').value.trim(),
        affiliation: $('#fmAffil').value.trim(),
        abstract: $('#fmAbstract').value.trim(),
        keywords: $('#fmKeywords').value.trim(),
      },
    });
    $('#fmResult').innerHTML = `<div class="mt"><a class="btn primary" href="${esc(r.download)}" download>⬇ 下载 Word</a>
      <span class="mini">模板：${esc(r.template)} ｜ 段落：${r.paragraphs}</span></div>`;
  } catch (e) { toast(e.message, true); }
}

/* ---------------- 数据分析 ---------------- */
function _htmlTable(cols, rows) {
  return `<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px">
    <tr>${cols.map((c) => `<th style="border:1px solid #ddd;padding:4px 6px;text-align:left">${esc(c)}</th>`).join('')}</tr>
    ${rows.map((row) => `<tr>${row.map((v) => `<td style="border:1px solid #ddd;padding:4px 6px">${esc(v)}</td>`).join('')}</tr>`).join('')}
  </table>`;
}

async function doData() {
  const csv = $('#daCsv').value.trim();
  if (!csv) return toast('请先粘贴或上传 CSV', true);
  try {
    const r = await api('/api/tools/data', { method: 'POST', body: { csv } });
    const desc = r.describe.map((d) => `<tr>
      <td style="border:1px solid #ddd;padding:4px 6px">${esc(d.col)}</td><td>${d.n}</td><td>${d.mean}</td>
      <td>${d.std}</td><td>${d.min}</td><td>${d.median}</td><td>${d.max}</td></tr>`).join('');
    let html = `<div class="mini mt"><b>数据规模：</b>${r.rows} 行 × ${r.cols} 列 ｜ 数值列：${esc(r.numeric_columns.join('、') || '无')}</div>`;
    if (r.describe.length) {
      html += `<div class="mt"><b>描述统计</b><table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px">
        <tr>${['列', 'n', '均值', '标准差', '最小', '中位数', '最大'].map((c) => `<th style="border:1px solid #ddd;padding:4px 6px;text-align:left">${c}</th>`).join('')}</tr>${desc}</table></div>`;
    }
    if (r.corr) {
      html += `<div class="mt"><b>相关系数（Pearson）</b>${_htmlTable(r.corr.columns, r.corr.matrix.map((row) => row.map((v) => (v === null ? '' : v))))}</div>`;
    }
    const miss = Object.entries(r.missing).filter(([, v]) => v > 0);
    html += `<div class="mini mt"><b>缺失值：</b>${miss.length ? miss.map(([k, v]) => `${esc(k)}=${v}`).join('、') : '无'}</div>`;
    html += `<div class="mt"><b>数据预览（前 8 行）</b>${_htmlTable(r.preview.columns, r.preview.rows)}</div>`;
    $('#daResult').innerHTML = html;
  } catch (e) { toast(e.message, true); }
}

/* ---------------- 科研绘图 ---------------- */
async function doPlot() {
  const csv = $('#plCsv').value.trim();
  if (!csv) return toast('请先粘贴或上传 CSV', true);
  try {
    const r = await api('/api/tools/plot', {
      method: 'POST',
      body: {
        csv,
        x: $('#plX').value.trim(),
        ys: $('#plY').value.trim(),
        kind: $('#plKind').value,
        title: $('#plTitle').value.trim(),
        xlabel: $('#plXLabel').value.trim(),
        ylabel: $('#plYLabel').value.trim(),
      },
    });
    $('#plResult').innerHTML = `<div class="mt"><img src="${esc(r.url)}" style="max-width:100%;border:1px solid #eee" />
      <div class="mini">X：${esc(r.x)} ｜ Y：${esc((r.ys || []).join('、'))} ｜
      <a href="${esc(r.url)}" target="_blank">下载 PNG（300 dpi）</a></div></div>`;
  } catch (e) { toast(e.message, true); }
}

/* ---------------- AI PPT ---------------- */
async function doPpt() {
  const title = $('#ppTitle').value.trim();
  if (!title) return toast('请填写标题', true);
  try {
    const r = await api('/api/tools/ppt', {
      method: 'POST',
      body: {
        title,
        subtitle: $('#ppSub').value.trim(),
        slides: $('#ppSlides').value,
      },
    });
    $('#ppResult').innerHTML = `<div class="mt"><a class="btn primary" href="${esc(r.download)}" download>⬇ 下载 PPT</a>
      <span class="mini">共 ${r.slides} 页</span></div>`;
  } catch (e) { toast(e.message, true); }
}

/* ---------------- 问卷设计 ---------------- */
async function doSurvey() {
  const topic = $('#svTopic').value.trim();
  if (!topic) return toast('请填写研究主题', true);
  const body = {
    topic,
    dimensions: $('#svDims').value.trim(),
    items: +$('#svItems').value || 20,
    scale: +$('#svScale').value || 5,
  };
  $('#svResult').innerHTML = '<div class="mini" style="margin-top:12px">生成中…</div>';
  try {
    const r = await api('/api/tools/survey', { method: 'POST', body });
    const demo = (r.demographics || [])
      .map((d, i) => `<div class="q-row"><span>${i + 1}. ${esc(d.stem)}</span><em>${esc((d.options || []).join(' / '))}</em></div>`)
      .join('');
    const secs = (r.sections || [])
      .map((s) => {
        const items = s.items
          .map((it, j) => `<div class="q-row"><span>${esc(it.text)}${it.reverse ? ' <em style="color:#f59e0b">（反向计分）</em>' : ''}</span><em>${j + 1}</em></div>`)
          .join('');
        return `<div class="mt"><b>${esc(s.dimension)}</b><div class="ref-list compact" style="margin-top:8px">${items}</div></div>`;
      })
      .join('');
    $('#svResult').innerHTML = `
      <div class="mt"><h3 style="margin:8px 0 4px">${esc(r.title)}</h3>
        <div class="mini">${esc(r.intro)}</div></div>
      <div class="mt"><b>基本信息</b><div class="ref-list compact" style="margin-top:8px">${demo}</div></div>
      ${secs}
      <hr style="margin:22px 0;border:none;border-top:1px solid #eee" />
      <div class="mini"><b>计分说明：</b>${esc(r.scoring)}</div>
      ${(r.notes || []).length ? `<div class="mini mt"><b>建议：</b>${(r.notes || []).map((n) => esc(n)).join('；')}</div>` : ''}
      <div class="mini mt">题目总数：${r.total_items} ｜ 来源：${r.source === 'llm' ? '大模型' : '本地模板'}</div>`;
  } catch (e) {
    $('#svResult').innerHTML = `<div class="mini mt" style="color:#ef4444">${esc(e.message)}</div>`;
  }
}

/* ---------------- templates ---------------- */
async function loadTemplates() {
  try {
    const list = await api('/api/templates');
    const dl = $('#tplList');
    if (!dl) return;
    dl.innerHTML = (list || [])
      .map((t) => `<option value="${esc(t.name)}">${esc(t.description || '')}</option>`)
      .join('');
  } catch {}
}

/* ---------------- boot ---------------- */
(async function boot() {
  bind();
  renderAgentGrid();
  await loadConfig();
  await loadTemplates();
  await loadDocProfiles();
  renderDocFields();
  await loadProjects();
  try {
    const h = await api('/api/health');
    if (!h.cjk_font) $('#createTip').textContent = '提示：未检测到中文字体，图表中文可能显示为方块';
  } catch {}
  showStep(1);
})();

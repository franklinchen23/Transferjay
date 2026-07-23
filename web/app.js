/* TransferJay prototype — plan picker + degree audit engine (v0) */
'use strict';

const $ = (id) => document.getElementById(id);
const CODE_RE = /[A-Z]{2}\.\d{3}\.\d{3}/g;
const ic = (name, cls = '') =>
  `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;

const state = {
  manifest: null,
  reqCache: new Map(),   // file -> parsed requirements JSON
  student: null,
  petitionsOn: new Set(),
};

/* ---------- loading ---------- */

async function loadJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

async function init() {
  try {
    state.manifest = await loadJSON('manifest.json');
  } catch (e) {
    $('db-status').textContent = 'Could not load program database: ' + e.message;
    return;
  }
  const progs = state.manifest.programs;
  const majors = progs.filter(p => p.type === 'major');
  const minors = progs.filter(p => p.type === 'minor');
  fillSelect($('major1'), majors, true);      // no preselection — user picks their own plan
  fillSelect($('major2'), majors, true);
  fillSelect($('minor1'), minors, true);
  fillSelect($('minor2'), minors, true);
  $('db-status').textContent =
    `${majors.length} majors and ${minors.length} minors loaded from the JHU e-catalogue harvest (2026–27 edition).`;

  for (const id of ['major1', 'major2', 'minor1', 'minor2'])
    $(id).addEventListener('change', renderAudit);
  $('pdf-input').addEventListener('change', handlePdf);
  $('school-input').addEventListener('input', schoolAutocomplete);
  $('manual-btn').addEventListener('click', () => fillEditor({ school: '', system: 'semester', courses: [], warnings: [] }));
  $('add-row').addEventListener('click', () => addEditorRow({}));
  $('evaluate-btn').addEventListener('click', () =>
    state.parsed?.kind === 'jhu_internal' ? confirmJhuAudit() : runEvaluation());
  $('use-in-audit').addEventListener('click', useInAudit);
}

/* ---------- school autocomplete (US colleges) ---------- */

let schoolDebounce = null;
function schoolAutocomplete() {
  clearTimeout(schoolDebounce);
  const q = $('school-input').value.trim();
  if (q.length < 2) { $('school-list').innerHTML = ''; return; }
  schoolDebounce = setTimeout(async () => {
    try {
      const r = await fetch('/api/schools?q=' + encodeURIComponent(q));
      const { matches } = await r.json();
      $('school-list').innerHTML = matches
        .map(n => `<option value="${n.replace(/"/g, '&quot;')}"></option>`).join('');
    } catch (e) { /* autocomplete is best-effort */ }
  }, 180);
}

/* ---------- transcript ingestion ---------- */

function setStatus(msg) {
  const el = $('ingest-status');
  el.hidden = false;
  el.innerHTML = msg;
}

async function handlePdf(ev) {
  const file = ev.target.files[0];
  ev.target.value = '';                       // allow re-picking the same file
  if (!file) return;
  setStatus(`Parsing "${file.name}"…`);
  const fd = new FormData();
  fd.append('transcript', file);
  fd.append('consent', $('consent-box').checked ? '1' : '0');
  let data;
  try {
    const r = await fetch('/api/parse-transcript', { method: 'POST', body: fd });
    data = await r.json();
    if (data.error) throw new Error(data.error);
  } catch (e) {
    setStatus(ic('x') + ' Could not parse the PDF: ' + e.message +
      ' — if this keeps happening, use "Enter courses manually".');
    return;
  }

  state.parsed = data;
  state.submissionId = data.submission_id || null;
  if (data.kind === 'jhu_internal') {
    fillJhuReview(data);
    setStatus(ic('check') + ` Recognized a JHU internal transcript` +
      (data.student_name ? ` for ${data.student_name}` : '') +
      ` — extracted ${data.student.courses.length} records (transfer awards + JHU coursework). ` +
      `Check the list below, fix anything wrong, then confirm.` +
      (data.warnings.length ? ` Notes: ${data.warnings.join(' ')}` : ''));
    return;
  }

  fillEditor(data);
  const who = [data.student_name, data.school].filter(Boolean).join(' — ');
  if (data.courses.length) {
    setStatus(ic('check') + ` Extracted ${data.courses.length} courses` +
      (who ? ` for ${who}` : '') + ` (${data.system} system` +
      (data.parser === 'ai' ? ', read by AI — check every row' : '') +
      `). Check the list below, fix anything wrong, then confirm.`);
  } else {
    setStatus(ic('alert') + ' No course lines recognized. ' + (data.warnings || []).join(' ') +
      ' You can enter courses manually below.');
  }
}

const SRC_LABEL = {
  jhu: ['JHU', 'jhu'],
  transfer_direct: ['Transfer (direct)', 'transfer'],
  transfer_generic: ['Transfer (generic)', 'generic'],
};

function fillJhuReview(data) {
  $('review').hidden = false;
  $('eval-card').hidden = true;
  $('school-input').value = 'Johns Hopkins University (internal transcript)';
  for (const rb of document.querySelectorAll('input[name="sys"]'))
    rb.checked = rb.value === 'semester';
  const t = $('course-editor');
  t.innerHTML = '<tr><th>Code</th><th>Title</th><th>Cr</th><th>Grade</th><th>Term</th><th>Type</th><th></th></tr>';
  for (const c of data.student.courses) {
    const tr = document.createElement('tr');
    tr.dataset.source = c.source;
    tr.dataset.status = c.status;
    tr.dataset.term = c.term || '';
    tr.dataset.fa = JSON.stringify(c.fa || []);
    const [srcLabel, srcCls] = SRC_LABEL[c.source];
    const inp = (cls, v) => `<td><input class="${cls}" value="${(v ?? '').toString().replace(/"/g, '&quot;')}"></td>`;
    tr.innerHTML = inp('c', c.code) + inp('t', c.title) + inp('u', c.credits) + inp('g', c.grade || '') +
      `<td class="alt">${c.term || '—'}${c.status === 'enrolled' ? ' (enrolled)' : ''}</td>` +
      `<td><span class="chip ${srcCls}">${srcLabel}</span></td>` +
      '<td><button class="del-row" title="remove">✕</button></td>';
    tr.querySelector('.del-row').addEventListener('click', () => tr.remove());
    t.appendChild(tr);
  }
  $('evaluate-btn').textContent = 'Looks correct — run the audit';
  $('parse-warnings').textContent = (data.warnings || []).join(' ');
  $('review').scrollIntoView({ behavior: 'smooth' });
}

function confirmJhuAudit() {
  const rows = [...$('course-editor').querySelectorAll('tr')].slice(1).map(tr => {
    const [code, title, cr, grade] = [...tr.querySelectorAll('input')].map(i => i.value.trim());
    return {
      code, title, credits: parseFloat(cr) || 0, grade: grade || undefined,
      term: tr.dataset.term || undefined, source: tr.dataset.source,
      status: tr.dataset.status, fa: JSON.parse(tr.dataset.fa || '[]'),
    };
  }).filter(r => r.code && r.credits > 0);
  state.student = { ...state.parsed.student, courses: rows };
  state.petitionsOn = new Set();
  $('student-loaded').hidden = false;
  $('student-label').textContent = state.student.label;
  renderPetitions();
  renderCreditsTable();
  renderAudit();
  $('results-card').scrollIntoView({ behavior: 'smooth' });
}

function fillEditor(parsed) {
  state.parsed = { ...(parsed || {}), kind: 'external' };
  $('review').hidden = false;
  $('eval-card').hidden = true;
  $('evaluate-btn').textContent = 'Looks correct — run the evaluation model';
  $('school-input').value = parsed.school || '';
  for (const rb of document.querySelectorAll('input[name="sys"]'))
    rb.checked = rb.value === (parsed.system || 'semester');
  const t = $('course-editor');
  t.innerHTML = '<tr><th>Subject</th><th>Number</th><th>Title</th><th>Units</th><th>Grade</th><th></th></tr>';
  for (const c of parsed.courses) addEditorRow(c);
  if (!parsed.courses.length) addEditorRow({});
  $('parse-warnings').textContent = (parsed.warnings || []).join(' ') +
    (parsed.ap_exams?.length ? ` Found ${parsed.ap_exams.length} AP exams — AP credit is handled separately by JHU and cannot fulfill KSAS Foundational Abilities.` : '');
  $('review').scrollIntoView({ behavior: 'smooth' });
}

function addEditorRow(c) {
  const tr = document.createElement('tr');
  const cell = (cls, val, ph) =>
    `<td><input class="${cls}" value="${(val ?? '').toString().replace(/"/g, '&quot;')}" placeholder="${ph}"></td>`;
  tr.innerHTML = cell('s', c.subject, 'CHEM') + cell('n', c.number, '1A') +
    cell('t', c.title, 'General Chemistry') + cell('u', c.units, '4.0') + cell('g', c.grade, 'A') +
    '<td><button class="del-row" title="remove">✕</button></td>';
  tr.querySelector('.del-row').addEventListener('click', () => tr.remove());
  $('course-editor').appendChild(tr);
}

function editorRows() {
  return [...$('course-editor').querySelectorAll('tr')].slice(1).map(tr => {
    const [s, n, t, u, g] = [...tr.querySelectorAll('input')].map(i => i.value.trim());
    return { subject: s.toUpperCase(), number: n.toUpperCase(), title: t, units: parseFloat(u) || 0, grade: g.toUpperCase() };
  }).filter(r => r.subject && r.number && r.units > 0);
}

async function runEvaluation() {
  const majorSel = $('major1');
  const payload = {
    school: $('school-input').value,
    system: document.querySelector('input[name="sys"]:checked').value,
    major_name: majorSel.selectedOptions[0]?.textContent || '',
    courses: editorRows(),
    consent: $('consent-box').checked,
    submission_id: state.submissionId || null,
  };
  if (!payload.courses.length) { alert('Add at least one course first.'); return; }
  const r = await fetch('/api/evaluate', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  });
  state.evalData = await r.json();
  state.evalData.school = payload.school;
  renderEvaluation(state.evalData);
}

const BUCKET_LABEL = {
  direct: [ic('check') + ' likely direct equivalent', 'direct'],
  generic: [ic('doc') + ' generic credit likely', 'gen'],
  petition: [ic('scale') + ' worth petitioning', 'pet'],
  no_credit: [ic('x') + ' unlikely to transfer', 'no'],
};

function renderEvaluation(d) {
  $('eval-card').hidden = false;
  state.evalFilter = { buckets: new Set(Object.keys(BUCKET_LABEL)), q: '' };

  $('eval-totals').innerHTML =
    `<button class="bucket filter" data-bucket="direct" aria-pressed="true">${ic('check')} Direct <b>${d.totals.direct}</b> cr</button>` +
    `<button class="bucket filter" data-bucket="generic" aria-pressed="true">${ic('doc')} Generic <b>${d.totals.generic}</b> cr</button>` +
    `<button class="bucket filter" data-bucket="petition" aria-pressed="true">${ic('scale')} Petition-worthy <b>${d.totals.petition}</b> cr</button>` +
    `<button class="bucket filter" data-bucket="no_credit" aria-pressed="true">${ic('x')} No credit <b>${d.totals.no_credit}</b> cr</button>` +
    `<span class="bucket">Accepted vs cap <b>${d.accepted_counted}/${d.external_cap}</b></span>` +
    `<span class="bucket">≈ <b>${d.estimated_semesters}</b> semesters at JHU</span>` +
    `<span class="eval-search"><input id="eval-q" type="search" placeholder="filter courses…"></span>` +
    `<span class="hint" id="eval-count"></span>`;

  for (const btn of document.querySelectorAll('#eval-totals .filter'))
    btn.addEventListener('click', () => {
      const b = btn.dataset.bucket;
      const on = state.evalFilter.buckets;
      const allOn = on.size === Object.keys(BUCKET_LABEL).length;
      if (allOn) { on.clear(); on.add(b); }               // first click: solo this bucket
      else if (on.has(b) && on.size === 1) {              // clicking the solo bucket: back to all
        for (const k of Object.keys(BUCKET_LABEL)) on.add(k);
      } else if (on.has(b)) on.delete(b);
      else on.add(b);
      applyEvalFilter();
    });
  $('eval-q').addEventListener('input', () => {
    state.evalFilter.q = $('eval-q').value.trim().toLowerCase();
    applyEvalFilter();
  });

  $('eval-table').innerHTML =
    '<tr><th>Course</th><th>Sem cr</th><th>Prediction</th><th>JHU match</th><th>Why</th></tr>' +
    d.results.map(r => {
      const [label, cls] = BUCKET_LABEL[r.bucket];
      return `<tr data-bucket="${r.bucket}"><td>${r.subject} ${r.number} <span class="alt">${r.title}</span></td>` +
        `<td class="num">${r.units_sem}</td>` +
        `<td><span class="chip ${cls}">${label}</span></td>` +
        `<td>${r.jhu?.code || '—'}</td><td class="alt">${r.reason}</td></tr>`;
    }).join('');
  applyEvalFilter();
  $('eval-notes').textContent = (d.notes || []).join(' ') +
    (d.saved_to_bank ? ' ✓ Contributed to the research bank — thank you; this helps every future transfer student.'
      : d.duplicate ? ' Already in the research bank (identical evaluation) — not saved again.' : '');
  $('eval-card').scrollIntoView({ behavior: 'smooth' });
  useInAudit(false);   // audit renders below automatically; model table stays in view
}

function applyEvalFilter() {
  const { buckets, q } = state.evalFilter;
  let shown = 0, total = 0;
  for (const tr of document.querySelectorAll('#eval-table tr[data-bucket]')) {
    total++;
    const ok = buckets.has(tr.dataset.bucket) &&
      (!q || tr.textContent.toLowerCase().includes(q));
    tr.hidden = !ok;
    if (ok) shown++;
  }
  for (const btn of document.querySelectorAll('#eval-totals .filter')) {
    const on = buckets.has(btn.dataset.bucket);
    btn.setAttribute('aria-pressed', on);
    btn.classList.toggle('off', !on);
  }
  const c = $('eval-count');
  if (c) c.textContent = shown === total ? `${total} courses` : `showing ${shown} of ${total}`;
}

function useInAudit(scroll = true) {
  const d = state.evalData;
  if (!d) return;
  const s = {
    label: `Evaluated transcript — ${d.school || 'your previous school'}`,
    entry: 'incoming transfer', current_term: 'incoming',
    degree_total: 120, residency_required: 60, external_cap: 60,
    courses: [], petitions: [],
  };
  let trN = 0;
  d.results.forEach((r, i) => {
    const codes = (r.jhu?.code || '').match(/[A-Z]{2}\.\d{3}\.\d{3}/g) || [];
    if (r.bucket === 'direct') {
      if (codes.length)
        codes.forEach((code, j) => s.courses.push({
          code, title: `${r.title} (${r.subject} ${r.number})`,
          credits: Math.round(r.units_sem / codes.length * 10) / 10,
          source: 'transfer_direct', status: 'completed',
        }));
      else
        s.courses.push({ code: `TR.D.${trN++}`, title: `${r.title} (${r.subject} ${r.number})`, credits: r.units_sem, source: 'transfer_direct', status: 'completed' });
    } else if (r.bucket === 'generic') {
      s.courses.push({ code: `TR.G.${trN++}`, title: `${r.title} (${r.subject} ${r.number})`, credits: r.units_sem, source: 'transfer_generic', status: 'completed' });
    } else if (r.bucket === 'petition') {
      s.petitions.push({
        id: 'pred' + i, status: 'predicted',
        label: `Petition ${r.subject} ${r.number} ${r.title} → ${codes[0] || 'departmental review'}`,
        grants: [{ code: codes[0] || `TR.P.${trN++}`, title: r.title, credits: r.units_sem, source: codes.length ? 'transfer_direct' : 'transfer_generic' }],
        note: r.reason,
      });
    }
  });
  state.student = s;
  state.petitionsOn = new Set();
  $('student-loaded').hidden = false;
  $('student-label').textContent = s.label;
  renderPetitions();
  renderCreditsTable();
  renderAudit();
  if (scroll) $('results-card').scrollIntoView({ behavior: 'smooth' });
}

function fillSelect(sel, items, optional) {
  for (const p of items) {
    const o = document.createElement('option');
    o.value = p.file;
    o.textContent = p.program + (p.confidence === 'low' ? ' (low-confidence data)' : '');
    sel.appendChild(o);
  }
  if (!optional && items.length) sel.selectedIndex = 0;
}

function selectByText(sel, text) {
  for (const o of sel.options)
    if (o.textContent.includes(text)) { sel.value = o.value; return; }
}

/* ---------- student model ---------- */

function activeCourses() {
  const s = state.student;
  const list = s.courses.slice();
  for (const p of s.petitions || []) {
    if (state.petitionsOn.has(p.id)) {
      for (const g of p.grants) list.push({ ...g, status: 'completed', petitionPending: true });
    }
  }
  return list;
}

// index of codes that can FILL requirement slots (JHU courses + direct transfer equivalents)
function slotIndex(courses) {
  const idx = new Map();
  for (const c of courses) {
    if (c.source === 'transfer_generic') continue;
    const code = c.code.replace(/-\d+$/, '');
    const prev = idx.get(code);
    if (!prev || (prev.status === 'enrolled' && c.status === 'completed')) idx.set(code, c);
  }
  return idx;
}

/* ---------- requirements normalization ---------- */

function normalizeGroups(req) {
  // Returns groups: {name, rule, n, slots:[{codes:[...], label, credits}], poolTag, notes}
  return (req.requirement_groups || []).map(g => {
    const out = { name: g.name, rule: g.rule, n: g.n, notes: g.notes || '', slots: [], poolTag: g.pool_tag || null };
    const altMap = parseAlternatives(g.notes || '');
    if (g.slots) {                       // schema v2
      for (const s of g.slots) {
        const codes = [s.primary.code, ...(s.alternatives || []).map(a => a.code)];
        out.slots.push({ codes, label: `${s.primary.code} ${s.primary.title || ''}`.trim(), credits: s.primary.credits ?? 0 });
      }
    } else {                              // schema v1: flat courses + alternatives hidden in notes
      for (const c of (g.courses || [])) {
        const codes = [c.code, ...(altMap.get(c.code) || [])];
        out.slots.push({ codes, label: `${c.code} ${c.title || ''}`.trim(), credits: c.credits ?? 0 });
      }
    }
    if (!out.poolTag) {
      const m = /POS-Tag ([A-Z][A-Z-]+)/.exec(out.notes);
      if (m) out.poolTag = m[1];
    }
    return out;
  });
}

function parseAlternatives(notes) {
  const map = new Map();
  const add = (primary, alt) => {
    if (!map.has(primary)) map.set(primary, []);
    if (!map.get(primary).includes(alt)) map.get(primary).push(alt);
  };
  // split into sentences on ". Xx" boundaries (course codes like "AS.171.103" never match ". " + capital + lowercase)
  const sentences = notes.split(/\.\s+(?=[A-Z][a-z])/);
  for (const sent of sentences) {
    // "AS.xxx ... may be taken instead of AS.yyy" (possibly several per sentence)
    const insteadOf = [...sent.matchAll(/may be taken instead of (?:the )?([A-Z]{2}\.\d{3}\.\d{3})/g)];
    if (insteadOf.length) {
      let prevEnd = 0;
      for (const m of insteadOf) {
        const primary = m[1];
        for (const c of sent.slice(prevEnd, m.index).match(CODE_RE) || [])
          if (c !== primary) add(primary, c);
        prevEnd = m.index + m[0].length;
      }
      continue;
    }
    // "Alternatives for AS.xxx: AS.aaa ..., or AS.bbb ..."
    const m2 = /Alternatives for ([A-Z]{2}\.\d{3}\.\d{3}):(.*)$/.exec(sent);
    if (m2)
      for (const alt of m2[2].match(CODE_RE) || []) add(m2[1], alt);
  }
  return map;
}

/* ---------- audit engine ---------- */

function evaluateGroup(g, idx, courses) {
  const res = { group: g, slots: [], matchedCredits: 0, needsReview: false, done: false, missingCredits: 0 };

  if (g.slots.length) {
    for (const s of g.slots) {
      const hit = s.codes.map(c => idx.get(c)).find(Boolean);
      res.slots.push({ spec: s, course: hit || null });
      if (hit) res.matchedCredits += s.credits || hit.credits || 0;
    }
    const filled = res.slots.filter(s => s.course).length;
    if (g.rule === 'choose_n_courses') {
      res.done = filled >= (g.n || g.slots.length);
    } else if (g.rule === 'choose_n_credits') {
      res.done = res.matchedCredits >= (g.n || 0);
      res.missingCredits = Math.max(0, (g.n || 0) - res.matchedCredits);
    } else {
      res.done = filled === res.slots.length;
      res.missingCredits = res.slots.filter(s => !s.course).reduce((a, s) => a + (s.spec.credits || 3), 0);
    }
    return res;
  }

  // No course list: pool-tagged or free-form (electives, research, writing-in-major)
  if (g.poolTag) {
    const pool = courses.filter(c => (c.pos_tags || []).includes(g.poolTag));
    res.matchedCredits = pool.reduce((a, c) => a + c.credits, 0);
    res.poolCourses = pool;
    res.done = g.rule === 'choose_n_credits' ? res.matchedCredits >= (g.n || 0) : pool.length >= (g.n || 1);
    res.missingCredits = Math.max(0, (g.n || 0) - res.matchedCredits);
  } else if (/writing/i.test(g.name)) {
    const fa1 = courses.filter(c => (c.fa || []).includes('FA1'));
    res.matchedCredits = fa1.reduce((a, c) => a + c.credits, 0);
    res.poolCourses = fa1;
    res.done = res.matchedCredits >= (g.n || 0);
    res.missingCredits = Math.max(0, (g.n || 0) - res.matchedCredits);
    res.approx = 'counted from FA1-tagged courses; the catalogue further requires these credits to sit inside ONE major';
  } else {
    res.needsReview = true;
    res.missingCredits = g.n || 0;
  }
  return res;
}

/* ---------- reverse matching: unfilled slot -> petition candidate ---------- */

// courses the student has that are NOT already filling a requirement slot
function candidatePool(idx) {
  const pool = [];
  const seen = new Set();
  const push = (o) => {
    const k = o.label.toLowerCase();
    if (!seen.has(k)) { seen.add(k); pool.push(o); }
  };
  for (const r of state.evalData?.results || []) {
    if (r.bucket === 'no_credit') continue;
    if (r.jhu?.code && idx.has(r.jhu.code)) continue;   // already fills a slot
    push({ label: `${r.subject} ${r.number} — ${r.title}`, subject: r.subject,
           number: r.number, title: r.title, credits: r.units_sem,
           school: /irvine/i.test(state.evalData?.school || '') ? 'uci' : (state.evalData?.school || '') });
  }
  for (const c of state.student?.courses || []) {
    if (c.source !== 'transfer_generic') continue;      // generic credit fills no slot
    push({ label: c.title, subject: '', number: c.code, title: c.title, credits: c.credits });
  }
  return pool;
}

async function loadSlotCandidates(audits, idx) {
  state.slotCandidates = {};
  const slots = [];
  const seen = new Set();
  for (const a of audits)
    for (const g of a.groups)
      for (const sl of g.slots || [])
        if (!sl.course) {
          const code = sl.spec.codes[0];
          if (!seen.has(code)) {
            seen.add(code);
            slots.push({ code, title: sl.spec.label.replace(code, '').trim() });
          }
        }
  const courses = candidatePool(idx);
  if (!slots.length || !courses.length) return;
  try {
    const r = await fetch('/api/slot-candidates', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ slots, courses }),
    });
    state.slotCandidates = (await r.json()).candidates || {};
  } catch (e) { /* suggestions are best-effort */ }
}

/* ---------- rendering ---------- */

function renderPetitions() {
  const box = $('petitions');
  if (!(state.student.petitions || []).length) { box.innerHTML = ''; return; }
  box.innerHTML = '<p class="loaded-label">Petition &amp; what-if scenarios (toggle to see the effect):</p>';
  for (const p of state.student.petitions || []) {
    const row = document.createElement('label');
    row.className = 'petition-row';
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.checked = state.petitionsOn.has(p.id);
    cb.addEventListener('change', () => {
      cb.checked ? state.petitionsOn.add(p.id) : state.petitionsOn.delete(p.id);
      renderAudit();
    });
    const span = document.createElement('span');
    span.innerHTML = `${p.label} <span class="chip petition">${p.status}</span>` +
      (p.note ? `<span class="petition-note">${p.note}</span>` : '');
    row.append(cb, span);
    box.appendChild(row);
  }
}

function renderCreditsTable() {
  const t = $('credits-table');
  const rows = state.student.courses.map(c => {
    const src = { jhu: 'JHU', transfer_direct: 'Transfer (direct)', transfer_generic: 'Transfer (generic)' }[c.source];
    const cls = { jhu: 'jhu', transfer_direct: 'transfer', transfer_generic: 'generic' }[c.source];
    return `<tr><td>${c.code.replace(/-\d+$/, '')}</td><td>${c.title}</td>` +
      `<td class="num">${c.credits}</td>` +
      `<td><span class="chip ${cls}">${src}</span>${c.petitioned ? '<span class="chip petition">won by petition</span>' : ''}` +
      `${c.status === 'enrolled' ? '<span class="chip enrolled">enrolled</span>' : ''}</td></tr>`;
  });
  t.innerHTML = '<tr><th>Code</th><th>Course</th><th>Cr</th><th>Type</th></tr>' + rows.join('');
  $('credits-summary').textContent = `Credit records (${state.student.courses.length})`;
}

async function renderAudit() {
  if (!state.student) return;
  const files = ['major1', 'major2', 'minor1', 'minor2'].map(id => $(id).value).filter(Boolean);
  const uniq = [...new Set(files)];
  const reqs = [];
  for (const f of uniq) {
    if (!state.reqCache.has(f))
      state.reqCache.set(f, await loadJSON(state.manifest.requirements_dir + f));
    reqs.push(state.reqCache.get(f));
  }

  const courses = activeCourses();
  const idx = slotIndex(courses);
  const s = state.student;

  // ----- credit totals -----
  const externalAll = courses.filter(c => c.source !== 'jhu');
  const externalRaw = externalAll.reduce((a, c) => a + c.credits, 0);
  const externalCounted = Math.min(externalRaw, s.external_cap);
  const jhuDone = courses.filter(c => c.source === 'jhu' && c.status === 'completed').reduce((a, c) => a + c.credits, 0);
  const jhuEnrolled = courses.filter(c => c.source === 'jhu' && c.status === 'enrolled').reduce((a, c) => a + c.credits, 0);
  const applied = jhuDone + externalCounted;
  const afterTerm = applied + jhuEnrolled;
  const remaining = Math.max(0, s.degree_total - afterTerm);

  // ----- audits -----
  const audits = reqs.map(r => {
    const groups = normalizeGroups(r).map(g => evaluateGroup(g, idx, courses));
    const requiredGroups = groups.filter(g => !g.needsReview);
    const doneGroups = requiredGroups.filter(g => g.done).length;
    const missingCredits = groups.reduce((a, g) => a + g.missingCredits, 0);
    return { req: r, groups, progress: requiredGroups.length ? doneGroups / requiredGroups.length : 0, missingCredits };
  });

  const unfilled = audits.reduce((a, x) => a + x.missingCredits, 0);
  const incoming = s.current_term === 'incoming';
  const needSem = incoming
    ? Math.max(Math.ceil(remaining / 16), 4)
    : (Math.ceil(Math.max(remaining, Math.max(0, unfilled - jhuEnrolled)) / 16) || 0);
  const seq = ['Spring 2027', 'Fall 2027', 'Spring 2028', 'Fall 2028', 'Spring 2029'];
  const grad = incoming
    ? `≈ ${needSem} semesters`
    : (needSem === 0 ? 'End of ' + s.current_term : seq[Math.min(needSem - 1, seq.length - 1)]);

  // ----- tiles -----
  $('results-card').hidden = false;
  const tiles = [
    { v: applied.toFixed(1), l: `credits applied / ${s.degree_total}`, sub: jhuEnrolled ? `${jhuEnrolled} more enrolled this term` : '' },
    { v: remaining.toFixed(1), l: incoming ? 'credits still needed at JHU' : 'credits left after ' + s.current_term },
    { v: `${(jhuDone + jhuEnrolled).toFixed(0)} / ${s.residency_required}`, l: 'JHU residency credits', sub: incoming ? 'transfer students need 60 at JHU' : 'incl. current enrollment' },
    { v: `${externalRaw.toFixed(1)} / ${s.external_cap}`, l: 'external credit cap', sub: externalRaw > s.external_cap ? `⚠ ${(externalRaw - s.external_cap).toFixed(1)} over cap — choose what to bank` : `${(s.external_cap - externalRaw).toFixed(1)} headroom` },
    { v: grad, l: incoming ? 'time to graduate' : 'projected graduation', sub: incoming ? 'incl. the 4-semester residency floor' : 'at ≤16 credits per semester' },
  ];
  $('tiles').innerHTML = tiles.map(t =>
    `<div class="tile"><div class="v">${t.v}</div><div class="l">${t.l}</div>${t.sub ? `<div class="sub">${t.sub}</div>` : ''}</div>`).join('');

  // ----- transfer bucket summary + petition what-if -----
  const b = (pred) => s.courses.filter(pred).reduce((a, c) => a + c.credits, 0);
  const pets = s.petitions || [];
  const allOn = pets.length > 0 && pets.every(p => state.petitionsOn.has(p.id));
  const offCredits = pets.filter(p => !state.petitionsOn.has(p.id))
    .reduce((a, p) => a + p.grants.reduce((x, g) => x + (g.credits || 0), 0), 0);
  const whatif = !pets.length ? '' : allOn
    ? `<button class="bucket filter whatif" id="petition-whatif" aria-pressed="true">${ic('scale')} Petitions assumed won — undo</button>`
    : `<button class="bucket filter whatif" id="petition-whatif" aria-pressed="false">${ic('scale')} What if my petitions win? <b>+${offCredits.toFixed(1)}</b> cr</button>`;
  $('bucket-summary').innerHTML = '<div class="bucket-bar">' +
    `<span class="bucket">${ic('check')} Direct equivalents <b>${b(c => c.source === 'transfer_direct').toFixed(1)}</b> cr</span>` +
    `<span class="bucket">${ic('doc')} Generic credit only <b>${b(c => c.source === 'transfer_generic').toFixed(1)}</b> cr</span>` +
    whatif + '</div>';
  const wbtn = $('petition-whatif');
  if (wbtn) wbtn.addEventListener('click', () => {
    state.petitionsOn = allOn ? new Set() : new Set(pets.map(p => p.id));
    renderPetitions();
    renderAudit();
  });

  // ----- reverse matching: what could fill each unfilled slot? -----
  await loadSlotCandidates(audits, idx);

  // ----- per-program checklists -----
  $('checklists').innerHTML = audits.length ? ''
    : '<p class="hint">Pick a major in step 1 to see the requirement-by-requirement audit.</p>';
  for (const a of audits) $('checklists').appendChild(renderProgram(a));
}

function renderProgram(a) {
  const el = document.createElement('div');
  el.className = 'program-block';
  const conf = a.req.confidence === 'low' ? ' · ⚠ low-confidence extraction' : '';
  el.innerHTML = `<h3>${a.req.program}</h3>
    <p class="program-meta">${a.req.type} · ${a.req.school || ''} · source: e-catalogue ${a.req.catalog_year || '2026–27'}${conf}</p>
    <div class="prog-progress"><div style="width:${Math.round(a.progress * 100)}%"></div></div>`;

  for (const g of a.groups) {
    const box = document.createElement('div');
    box.className = 'group';
    const ruleTxt = g.group.rule === 'all' ? 'all required'
      : g.group.rule === 'choose_n_courses' ? `choose ${g.group.n} courses`
      : `≥ ${g.group.n} credits`;
    box.innerHTML = `<h4>${g.done ? ic('check', 'g-done') : g.needsReview ? ic('search', 'g-review') : ic('doc', 'g-open')} ${g.group.name}<span class="rule">${ruleTxt}</span></h4>`;

    for (const sl of g.slots || []) {
      const row = document.createElement('div');
      const c = sl.course;
      const inProgress = c && c.status === 'enrolled';
      row.className = 'slot ' + (c ? (inProgress ? 'progress' : 'ok') : 'miss');
      const srcChip = !c ? '' :
        c.petitionPending ? '<span class="chip petition">if petition wins</span>' :
        inProgress ? '<span class="chip enrolled">enrolled now</span>' :
        c.source === 'jhu' ? '<span class="chip jhu">JHU</span>' : '<span class="chip transfer">transfer</span>';
      const alts = sl.spec.codes.length > 1 ? `<span class="alt">or ${sl.spec.codes.slice(1).join(' / ')}</span>` : '';
      const why = c ? `<span class="why">← ${c.title || c.code}</span>` : '';
      row.innerHTML = `<span class="mark">${c ? (inProgress ? ic('clock') : ic('check')) : ic('x')}</span>` +
        `<span>${sl.spec.label} ${alts} ${srcChip} ${why}</span>`;
      box.appendChild(row);

      if (!c) {
        const cands = state.slotCandidates?.[sl.spec.codes[0]];
        if (cands?.length) {
          const s = document.createElement('div');
          s.className = 'slot-suggest';
          s.innerHTML = cands.map(x =>
            `<div class="cand ${x.strength}"><span class="cand-tag">${
              x.strength === 'strong' ? ic('bulb') + ' strong candidate' :
              x.strength === 'moderate' ? ic('bulb') + ' possible' : ic('bulb') + ' long shot'
            }</span> <b>${x.label}</b>` +
            `${x.credits ? ` <span class="alt">(${x.credits} cr)</span>` : ''}` +
            `${x.why ? ` <span class="alt">— ${x.why}</span>` : ''}</div>`).join('');
          box.appendChild(s);
        }
      }
    }

    if (g.poolCourses) {
      const n = document.createElement('div');
      n.className = g.done ? 'review-note' : 'gap-note';
      n.textContent = `${g.matchedCredits} of ${g.group.n} credits matched` +
        (g.poolCourses.length ? ` (${g.poolCourses.map(c => c.code.replace(/-\d+$/, '')).join(', ')})` : '') +
        (g.approx ? ` — ${g.approx}` : '');
      box.appendChild(n);
    } else if (g.needsReview) {
      const n = document.createElement('div');
      n.className = 'review-note';
      n.textContent = `Needs departmental review — the catalogue defines this by approval, not a course list. ${g.group.notes}`;
      box.appendChild(n);
    } else if (!g.done && g.missingCredits) {
      const n = document.createElement('div');
      n.className = 'gap-note';
      n.textContent = `Missing ≈ ${g.missingCredits} credits in this group.`;
      box.appendChild(n);
    }
    el.appendChild(box);
  }
  return el;
}

init();

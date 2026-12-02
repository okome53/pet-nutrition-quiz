'use strict';
/* テストと採点の画面と、勉強の画面（study.js）でも使う問の文と解説の描き方。部品（el・byId・button・store など）と起動は app.js、純関数は core.js にある。
   index.html は questions.js → core.js → exam.js → study.js → app.js の順に読む（app.js の最後で起動する）。 */

/* ---- テスト（1 問 1 画面。入力のたびに画面を描き直さない＝変換中の字を消さない） ---- */
function startTest(ids) {
  app.test = { ids, answers: ids.map(id => emptyAnswer(app.qById.get(id))), index: 0, shownAt: 0, confirmAt: 0,
    confirmLeft: 0, jumps: [], progress: null, graded: false, results: null, before: {} };
  moveTest(0, false);
}

function isEmpty(i) {
  const t = app.test;
  const q = app.qById.get(t.ids[i]);
  return q.kind === 'fill' ? t.answers[i].every(v => normalize(v) === '') : t.answers[i] === null;
}

function moveTest(index, focusInput) {
  const t = app.test;
  t.index = Math.max(0, Math.min(index, t.ids.length - 1));
  t.shownAt = performance.now();
  t.confirmAt = 0;
  const heading = renderTest();
  showScreen('screen-test', heading);
  const first = byId('screen-test').querySelector('input.answer');
  if (focusInput && first) first.focus();
}

function progressText() {
  const t = app.test;
  const done = t.ids.filter((id, i) => isAnswered(app.qById.get(id), t.answers[i])).length;
  return `${t.index + 1} / ${t.ids.length}（答えた問 ${done} / ${t.ids.length}）`;
}

/* 答えが変わったときに、描き直さずに数と一覧の ✓ だけを直す */
function refreshMarks(i) {
  const t = app.test;
  t.progress.textContent = progressText();
  const done = isAnswered(app.qById.get(t.ids[i]), t.answers[i]);
  t.jumps[i].textContent = `${i + 1}${done ? ' ✓' : ''}`;
  t.jumps[i].classList.toggle('is-answered', done);
  t.jumps[i].setAttribute('aria-label', `${i + 1} 問目（${done ? '答えた' : 'まだ答えていない'}）`);
}

function renderTest() {
  const t = app.test;
  const q = app.qById.get(t.ids[t.index]);
  const heading = focusable(el('h2', 'q-no', `問 ${t.index + 1}`));
  const card = el('article', 'card');
  card.append(heading, el('p', 'q-meta', chapterNames(q)), renderPassage(q, true));
  card.appendChild(q.kind === 'fill' ? renderFields(q) : renderPicks(q));
  t.progress = el('p', 'progress', progressText());
  const nav = el('div', 'button-row');
  const prev = button('step', '← 前の問', () => moveTest(t.index - 1, false));
  const next = button('step', '次の問 →', () => moveTest(t.index + 1, false));
  prev.disabled = t.index === 0;
  next.disabled = t.index === t.ids.length - 1;
  nav.append(prev, next);
  byId('screen-test').replaceChildren(t.progress, card, nav, renderJump(), button('primary', '採点する', onGradeClick));
  if (t.confirmAt) byId('screen-test').appendChild(renderConfirm());
  return heading;
}

/* 文の本体。parts は segments・fillParts・contextParts の並び（空欄は ①② の枠、伏せた答えは ＿＿＿、今の問の答えは <mark>） */
function textLine(parts, cls) {
  const p = el('p', cls);
  for (const part of parts) {
    if (part.t === 'text') p.appendChild(document.createTextNode(part.s));
    else if (part.t === 'blank') p.appendChild(el('span', 'slot', circled(part.k)));
    else if (part.t === 'mask') p.appendChild(el('span', 'masked', '＿＿＿'));
    else p.appendChild(part.own ? el('mark', null, part.s) : el('span', 'filled', part.s));
  }
  return p;
}

/* 1 つの文を答えで埋めて出す（補足の関連文） */
function renderSentence(sid) {
  const s = SENTS[sid];
  const box = el('div', 'sentence');
  if (s.head) box.appendChild(el('p', 'sent-head', s.head));
  box.appendChild(textLine(fillParts(s.text, ANSWERS, null), 'sent-text'));
  return box;
}

/* 問の文と前後の文（build が選んだ同じ見出しのまとまり。見出しは上に 1 回だけ出す）。
   解く画面（solving。テストの問の画面と、勉強で答えを見る前の画面）: 前後の文は括弧の問だけに出し、ほかの問の空欄を答えで埋めた全文から、
   今の問の答え（活用だけ違う形も）だけを伏せる。ほかの問の答えは、同じテストに出る問の答えでも伏せない。問の文は空欄を枠で出す
   （前後の文があれば問の文全体も枠で囲む。app.css の .card > .has-ctx）。
   解説: どの文も答えで埋め、今の問の答えを <mark> で強調する。前後の文の範囲は解く画面と同じ（○× と選択問題はすぐ前とすぐ後） */
function renderPassage(q, solving) {
  const before = solving && q.kind !== 'fill' ? [] : q.before;
  const after = solving && q.kind !== 'fill' ? [] : q.after;
  const box = el('div', `sentence passage${before.length + after.length ? ' has-ctx' : ''}`);
  if (SENTS[q.sent].head) box.appendChild(el('p', 'sent-head', SENTS[q.sent].head));
  const own = SENTS[q.sent].text;
  const forms = answerForms(q);
  const ctx = sid => textLine(solving ? contextParts(SENTS[sid].text, ANSWERS, forms)
    : fillParts(SENTS[sid].text, ANSWERS, null), 'sent-text is-ctx');
  before.forEach(sid => box.appendChild(ctx(sid)));
  box.appendChild(textLine(solving ? segments(own) : fillParts(own, ANSWERS, q.id), 'sent-text is-own'));
  after.forEach(sid => box.appendChild(ctx(sid)));
  return box;
}

function renderFields(q) {
  const t = app.test, i = t.index;
  const box = el('div', 'fields');
  if ((q.groups || []).length) box.appendChild(el('p', 'hint', '同じ組の欄は順不同です。'));
  q.blanks.forEach((b, idx) => {
    const id = `answer-${i}-${idx}`;
    const row = el('div', 'field');
    const label = el('label', 'field-label', circled(b.k));
    label.htmlFor = id;
    const input = el('input', 'answer');
    input.type = 'text';
    input.id = id;
    input.value = t.answers[i][idx];
    for (const [k, v] of [['autocapitalize', 'off'], ['autocorrect', 'off'], ['autocomplete', 'off'], ['spellcheck', 'false'],
      ['enterkeyhint', idx < q.blanks.length - 1 || i < t.ids.length - 1 ? 'next' : 'done']]) input.setAttribute(k, v);
    input.addEventListener('input', () => { t.answers[i][idx] = input.value; refreshMarks(i); });
    input.addEventListener('keydown', ev => onFieldKey(ev, idx));
    row.append(label, input);
    if (b.unit) row.appendChild(el('span', 'unit', b.unit));
    box.appendChild(row);
  });
  return box;
}

/* Enter で次の欄へ、最後の欄なら次の問へ。日本語変換の確定の Enter では動かない */
function onFieldKey(ev, idx) {
  if (!isCommitEnter(ev)) return;
  ev.preventDefault();
  const t = app.test;
  const inputs = byId('screen-test').querySelectorAll('input.answer');
  if (idx + 1 < inputs.length) inputs[idx + 1].focus();
  else if (t.index + 1 < t.ids.length) moveTest(t.index + 1, true);
  else ev.target.blur();
}

/* 選択問題と ○× のボタン。選び直せる。選んだボタンには印を付ける（色だけで区別しない） */
function renderPicks(q) {
  const t = app.test, i = t.index;
  const opts = q.kind === 'tf' ? [{ v: true, label: '○' }, { v: false, label: '×' }]
    : q.choices.map(c => ({ v: c.k, label: `${c.k}　${c.t}` }));
  const list = el('div', q.kind === 'tf' ? 'picks picks-tf' : 'picks');
  for (const o of opts) {
    const picked = t.answers[i] === o.v;
    const btn = button(`pick${picked ? ' is-selected' : ''}`, picked ? `${o.label}（選んだ答え）` : o.label, () => {
      if (performance.now() - t.shownAt < ANSWER_GUARD_MS) return;
      t.answers[i] = o.v;
      renderTest();
      const picked = byId('screen-test').querySelector('.pick.is-selected');
      if (picked) picked.focus({ preventScroll: true });
    });
    btn.setAttribute('aria-pressed', picked ? 'true' : 'false');
    list.appendChild(btn);
  }
  return list;
}

function renderJump() {
  const t = app.test;
  const list = el('ol', 'jump');
  list.setAttribute('aria-label', '問の一覧');
  t.jumps = t.ids.map((id, i) => {
    const btn = button('jump-btn', '', () => moveTest(i, false));
    if (i === t.index) btn.setAttribute('aria-current', 'step');
    const li = el('li');
    li.appendChild(btn);
    list.appendChild(li);
    return btn;
  });
  t.ids.forEach((id, i) => refreshMarks(i));
  return list;
}

/* 未入力があれば画面の中で 2 段階にする（ブラウザの確認ダイアログは使わない） */
function onGradeClick() {
  const t = app.test;
  const left = t.ids.filter((id, i) => !isAnswered(app.qById.get(id), t.answers[i])).length;
  if (!left) { doGrade(); return; }
  t.confirmAt = performance.now();
  t.confirmLeft = left;
  renderTest();
  byId('grade-confirm-text').focus();
}

function renderConfirm() {
  const t = app.test;
  const box = el('div', 'reset-confirm');
  const text = focusable(el('p', null, `未入力が ${t.confirmLeft} 問あります。未入力の欄は × として記録します。`));
  text.id = 'grade-confirm-text';
  const row = el('div', 'button-row');
  row.append(button('danger', 'このまま採点', () => {
    if (performance.now() - t.confirmAt >= ANSWER_GUARD_MS) doGrade();
  }), button(null, '戻る', () => { t.confirmAt = 0; renderTest(); }));
  box.append(text, row);
  return box;
}

/* 採点して、問ごとにまとめて記録する（同じ時刻）。採点直後の記録は「合っていた」の取り消しのために残す */
function doGrade() {
  const t = app.test;
  if (!t || t.graded) return;
  const g = gradeTest(t.ids.map(id => app.qById.get(id)), t.answers);
  const at = Date.now();
  for (const r of g.results) {
    app.records = recordAnswer(app.records, r.id, r.ok, at);
    t.before[r.id] = app.records[r.id];
  }
  t.graded = true;
  t.results = g.results;
  saveRecords();
  showScreen('screen-score', renderScore());
}

/* ---- 採点と解説 ---- */
function scoreHeadText() {
  const rs = app.test.results;
  return `${rs.length} 問中 ${rs.filter(isQuestionOk).length} 問正解`;
}

function renderScore() {
  const t = app.test;
  const heading = focusable(el('h2', 'score-head', scoreHeadText()));
  heading.id = 'score-head';
  const summary = el('ol', 'score-list');
  const details = el('div', 'score-details');
  t.results.forEach((r, i) => {
    const li = el('li');
    li.appendChild(button('score-jump', '', () => {
      const item = byId(`score-item-${i}`);
      item.scrollIntoView({ block: 'start' });
      item.querySelector('h3').focus({ preventScroll: true });
    }));
    summary.appendChild(li);
    details.appendChild(renderScoreItem(i));
  });
  byId('screen-score').replaceChildren(heading, el('p', 'hint', '問を押すと、その問の解説へ移ります。'), summary, details,
    button('primary', 'トップへ戻る', goTop));
  t.results.forEach((r, i) => refreshSummary(i));
  return heading;
}

function refreshSummary(i) {
  const ok = isQuestionOk(app.test.results[i]);
  const btn = byId('screen-score').querySelectorAll('.score-jump')[i];
  btn.textContent = `${i + 1}. ${ok ? '○ 正解' : '× 不正解'}`;
  btn.className = `score-jump ${ok ? 'is-ok' : 'is-ng'}`;
}

function renderScoreItem(i) {
  const t = app.test;
  const q = app.qById.get(t.ids[i]);
  const r = t.results[i];
  const ok = isQuestionOk(r);
  const item = el('section', `score-item ${ok ? 'is-ok' : 'is-ng'}`);
  item.id = `score-item-${i}`;
  item.appendChild(focusable(el('h3', 'result-head', `${i + 1} 問目　${ok ? '○ 正解' : '× 不正解'}`)));
  appendExplHead(item, q);
  if (q.kind === 'fill') item.appendChild(renderBlankResults(q, r, i));
  else {
    const given = t.answers[i] === null ? '未入力' : answerLabel(Object.assign({}, q, { answer: t.answers[i] }));
    item.appendChild(el('p', 'your-answer', `あなたの答え: ${given} ／ 正解: ${answerLabel(q)}`));
  }
  appendExpl(item, q);
  return item;
}

/* 解説の頭（採点の画面と、勉強で答えを見た後の画面で同じ）: 要確認の札・章・組の追加の正解の説明 */
function appendExplHead(box, q) {
  if (q.unsure) box.appendChild(el('p', 'badge-unsure', '要確認（読みに自信がない答えです。原本で確かめてください）'));
  box.appendChild(el('p', 'q-meta', chapterNames(q)));
  if (q.kind === 'fill') for (const note of groupNotes(q)) box.appendChild(el('p', 'group-note', note));
}

/* 解説の本体（同じく共通）: 答えで埋めた問の文と前後の文（今の問の答えは <mark>）・PDF のページ・補足の関連文 */
function appendExpl(box, q) {
  const expl = el('div', 'expl');
  expl.append(renderPassage(q, false), el('p', 'where', whereLabel(q.page, q.side)));
  box.appendChild(expl);
  if (q.related && SENTS[q.related.sent]) {
    const rel = SENTS[q.related.sent];
    const aside = el('aside', 'related');
    aside.append(el('p', 'related-head', `補足（${whereLabel(rel.page, rel.side)}）`), renderSentence(q.related.sent));
    box.appendChild(aside);
  }
}

/* 欄ごとの ○×。× の欄（未入力を除く）にだけ「合っていた」を出し、押したら「取り消す」に変える */
function renderBlankResults(q, r, i) {
  const list = el('ol', 'blank-results');
  q.blanks.forEach((b, idx) => {
    const res = r.blanks[idx];
    const given = app.test.answers[i][idx];
    const li = el('li', `blank-result ${res.ok || res.accepted ? 'is-ok' : 'is-ng'}`);
    const mark = res.ok ? '○' : res.accepted ? '○（合っていた）' : '×';
    li.appendChild(el('p', null, `${circled(b.k)} ${mark}　あなたの答え: ${res.empty ? '未入力' : given}`));
    if (!res.ok) li.appendChild(el('p', 'correct', correctText(q, b)));
    if (!res.ok && !res.empty) {
      li.appendChild(button(res.accepted ? 'ghost' : 'accept', res.accepted ? '取り消す' : '合っていた',
        () => onAccept(i, b.k, !res.accepted)));
    }
    list.appendChild(li);
  });
  return list;
}

/* × の欄の正解。組の追加の正解がある組の欄は、上の説明（groupNotes）の候補を指す */
function correctText(q, b) {
  const gi = (q.groups || []).findIndex(g => g.includes(b.k));
  if (gi >= 0 && extrasOf(q, gi + 1).length) return '正解: 上の候補のうち、ほかの欄に書いていないもの';
  return `正解: ${blankAnswerText(b)}`;
}

/* 欄の答えの文（答え・単位・別の書き方）。「10（%）」「炭水化物（別の書き方: たんすいかぶつ）」 */
function blankAnswerText(b) {
  const alt = b.also.length ? `（別の書き方: ${b.also.join('・')}）` : '';
  return `${b.answer}${b.unit ? `（${b.unit}）` : ''}${alt}`;
}

/* 「合っていた」・「取り消す」。全欄 ○ になれば記録を ○ にし（解いた回数は増やさない）、戻れば採点直後の記録に戻す */
function onAccept(i, k, on) {
  const t = app.test;
  const id = t.ids[i];
  t.results[i] = acceptBlank(t.results[i], k, on);
  app.records = withRecord(app.records, id, overrideRecord(t.before[id], isQuestionOk(t.results[i])));
  saveRecords();
  const old = byId(`score-item-${i}`);
  const item = renderScoreItem(i);
  old.replaceWith(item);
  byId('score-head').textContent = scoreHeadText();
  refreshSummary(i);
  const again = Array.from(item.querySelectorAll('.blank-result'))[app.qById.get(id).blanks.findIndex(b => b.k === k)];
  const btn = again && again.querySelector('button');
  if (btn) btn.focus();
}

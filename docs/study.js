'use strict';
/* 勉強の画面（1 問 1 画面の暗記カード）。問を見て思い出し、「答えを見る」で答えと解説を出す。
   「○ 覚えていた」「× 覚えていなかった」を押すと、テストと同じ記録に 1 回分を足して保存し、次の問へ進む。
   部品・保存・起動は app.js、問の文と解説の描き方（renderPassage・appendExplHead・appendExpl・blankAnswerText）は exam.js、純関数は core.js にある。
   index.html は questions.js → core.js → exam.js → study.js → app.js の順に読む。 */

/* ---- 勉強（押した ○× は 1 問ずつその場で記録するので、途中でトップへ戻っても確かめない） ---- */
function startStudy(ids) {
  app.study = { ids, index: 0, shownAt: 0, revealed: false, revealedAt: 0, ok: 0, ng: 0 };
  showStudyCard(0);
}

function showStudyCard(index) {
  const s = app.study;
  s.index = index;
  s.revealed = false;
  s.shownAt = performance.now();
  showScreen('screen-study', renderStudy());
}

/* 答えを見る前: 問の文（空欄は ①② の枠）と前後の文（今の問の答えだけ伏せる）。
   答えを見た後: 解説の頭・正解・答えで埋めた文（今の問の答えは <mark>）・PDF のページ・補足。返すのは見出し */
function renderStudy() {
  const s = app.study;
  const q = app.qById.get(s.ids[s.index]);
  const heading = focusable(el('h2', 'q-no', `問 ${s.index + 1}${s.revealed ? '　答え' : ''}`));
  const card = el('article', 'card');
  card.appendChild(heading);
  if (s.revealed) {
    appendExplHead(card, q);
    card.appendChild(renderStudyAnswer(q));
    appendExpl(card, q);
  } else {
    card.append(el('p', 'q-meta', chapterNames(q)), renderPassage(q, true));
    const prompt = renderStudyPrompt(q);
    if (prompt) card.appendChild(prompt);
  }
  byId('screen-study').replaceChildren(el('p', 'progress', `勉強 ${s.index + 1} / ${s.ids.length}`), card,
    s.revealed ? renderStudyMarks() : button('primary', '答えを見る', onReveal));
  return heading;
}

/* 答えを見る前の、問の形の手がかり。選択問題は選択肢を文で並べる（押して答えるボタンにはしない）。○× は考えることを書く */
function renderStudyPrompt(q) {
  if (q.kind === 'tf') return el('p', 'hint', '正しい（○）か誤り（×）かを考えてから、答えを見ます。');
  if (q.kind !== 'choice') return null;
  const list = el('ul', 'study-choices');
  for (const c of q.choices) list.appendChild(el('li', null, `${c.k}　${c.t}`));
  return list;
}

/* 正解。括弧の問は欄ごとに答え・単位・別の書き方を並べる（組の追加の正解は上の説明に出る） */
function renderStudyAnswer(q) {
  if (q.kind !== 'fill') return el('p', 'correct study-answer', `正解: ${answerLabel(q)}`);
  const list = el('ol', 'blank-results');
  for (const b of q.blanks) {
    const li = el('li', 'blank-result study-answer');
    li.appendChild(el('p', 'correct', `${circled(b.k)} 正解: ${blankAnswerText(b)}`));
    list.appendChild(li);
  }
  return list;
}

function renderStudyMarks() {
  const row = el('div', 'button-row study-marks');
  row.append(button('remembered', '○ 覚えていた', () => onMark(true)),
    button('forgot', '× 覚えていなかった', () => onMark(false)));
  return row;
}

/* 問を出した直後の押下は受け付けない（前の問の ○× の二度押しが、そのまま「答えを見る」にならないように） */
function onReveal() {
  const s = app.study;
  if (!s || s.revealed || performance.now() - s.shownAt < ANSWER_GUARD_MS) return;
  s.revealed = true;
  s.revealedAt = performance.now();
  renderStudy().focus();
}

/* 覚えていたか。テストと同じ記録に 1 回分を足して（○ なら ○ の回数も）保存し、次の問へ進む。
   答えを出した直後の押下（「答えを見る」の二度押し）と、同じ問の 2 回目の記録は受け付けない */
function onMark(ok) {
  const s = app.study;
  if (!s || !s.revealed || performance.now() - s.revealedAt < ANSWER_GUARD_MS) return;
  s.revealed = false;
  app.records = recordAnswer(app.records, s.ids[s.index], ok, Date.now());
  saveRecords();
  if (ok) s.ok += 1;
  else s.ng += 1;
  if (s.index + 1 < s.ids.length) showStudyCard(s.index + 1);
  else {
    s.endAt = performance.now();
    showScreen('screen-study', renderStudyEnd());
  }
}

/* 終わりの画面を出した直後の押下は受け付けない（最後の ○× の二度押しで、この回の数の画面が消えないように） */
function endGuarded() {
  return !app.study || performance.now() - app.study.endAt < ANSWER_GUARD_MS;
}

/* 最後の問の後: この回の ○ と × の数 */
function renderStudyEnd() {
  const s = app.study;
  const heading = focusable(el('h2', 'score-head', `${s.ids.length} 問中 ${s.ok} 問を覚えていた`));
  byId('screen-study').replaceChildren(heading,
    el('p', 'study-count', `○ 覚えていた ${s.ok} 問・× 覚えていなかった ${s.ng} 問`),
    el('p', 'hint', '記録はトップの正答率に入っています。'),
    button('study-again', 'もう一度（同じ設定）', onStudyAgain), button('primary', 'トップへ戻る', () => { if (!endGuarded()) goTop(); }));
  return heading;
}

/* 同じ設定（章・出す問・問数）で、今の記録から問を選び直して始める。出せる問が無ければトップでその理由を出す */
function onStudyAgain() {
  if (endGuarded()) return;
  const why = startFromSettings();
  if (!why) return;
  goTop();
  showStartError(why);
  byId('start-error').focus();
}

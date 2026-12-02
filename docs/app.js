'use strict';
/* 画面の部品・保存・トップ・起動。テストと採点の画面は exam.js、勉強の画面は study.js、純関数は core.js、問題データは questions.js（CHAPTERS・CHAPTER_STATUS・SENTS・ANSWERS・QUESTIONS）にある。
   文字はすべて textContent で入れる（データの文を HTML として解釈させない）。
   ブラウザ内に保存するのは設定と解答の記録だけ。解いている途中の答えは保存しない。 */

const SETTINGS_KEY = 'pet-nutrition-quiz:v1:settings';
const RECORDS_KEY = 'pet-nutrition-quiz:v1:records';
/* 形の違う記録は集計に使わず、消さずにここへ退避する */
const RECORDS_BAD_KEY = 'pet-nutrition-quiz:v1:records-bad';
const SCREENS = ['screen-top', 'screen-test', 'screen-score', 'screen-study'];
/* 問を出してからこの時間はボタンの解答を受け付けない（前の画面のボタンの二度押し対策。人が読んで選ぶより十分短い） */
const ANSWER_GUARD_MS = 400;

const app = {
  chapters: [], questions: [], qById: new Map(), names: {},
  status: {},      // 章ごとの状態。'partial'＝転記中（questions.js の CHAPTER_STATUS）
  settings: null,
  records: {},     // core.js の splitRecords を通した記録
  test: null,      // { ids, answers, index, shownAt, confirmAt, confirmLeft, jumps, progress, graded, results, before }
  study: null,     // { ids, index, shownAt, revealed, revealedAt, ok, ng }（study.js）
  leaveArmed: false, leaveArmedAt: 0,
};

/* 0 以上 1 未満の乱数。暗号用の乱数が使えないブラウザでは Math.random に落とす */
function rng() {
  const c = window.crypto;
  if (c && typeof c.getRandomValues === 'function') {
    const buf = new Uint32Array(1);
    c.getRandomValues(buf);
    return buf[0] / 4294967296;
  }
  return Math.random();
}

/* ---- 保存層。保存領域が使えない環境（プライベートブラウズ・容量超過など）では、メモリに持ってその場限りで動く ---- */
const store = (() => {
  let usable = true;
  const mem = {};
  try {
    const probe = 'pet-nutrition-quiz:__probe';
    window.localStorage.setItem(probe, '1');
    window.localStorage.removeItem(probe);
  } catch (e) {
    usable = false;
  }
  return {
    get usable() { return usable; },
    /* 保存されていなければ null。JSON として読めなければ文字列のまま返す（記録なら splitRecords が退避に回す） */
    get(key) {
      if (!usable) return key in mem ? mem[key] : null;
      let raw;
      try { raw = window.localStorage.getItem(key); } catch (e) { return null; }
      if (raw === null) return null;
      try { return JSON.parse(raw); } catch (e) { return raw; }
    },
    /* 保存できれば true。途中で保存できなくなったら、以後はメモリに持つ */
    set(key, value) {
      if (usable) {
        try { window.localStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { usable = false; }
      }
      mem[key] = value;
      return false;
    },
  };
})();

/* SIMPLIFIED(2026-12-01): 記録は起動時に 1 回読み、保存のたびに全体を書く。2 つのタブで同時に解くと、後から保存した側だけが残る — 複数タブ・複数端末で使う声が出たら、保存の直前に読み直して足し合わせる */
function loadRecords() {
  const { good, bad } = splitRecords(store.get(RECORDS_KEY));
  if (bad.length) {
    const kept = store.get(RECORDS_BAD_KEY);   // 前回までの退避分に足す。退避先の中身が配列でなくても捨てない
    store.set(RECORDS_BAD_KEY, (Array.isArray(kept) ? kept : (kept === null ? [] : [kept])).concat(bad));
    store.set(RECORDS_KEY, good);
  }
  return good;
}

function saveRecords() {
  store.set(RECORDS_KEY, app.records);
  byId('storage-note').hidden = store.usable;
}

/* ---- 画面の部品 ---- */
function byId(id) { return document.getElementById(id); }

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(cls, text, onClick) {
  const node = el('button', cls, text);
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function focusable(node) {
  node.tabIndex = -1;
  return node;
}

function showScreen(id, focusTarget) {
  for (const s of SCREENS) byId(s).hidden = s !== id;
  byId('to-top').hidden = id === 'screen-top';
  disarmLeave();
  window.scrollTo(0, 0);
  if (focusTarget) focusTarget.focus();
}

function showFatal(message) {
  for (const s of SCREENS) byId(s).hidden = true;
  byId('to-top').hidden = true;
  const box = byId('fatal');
  box.textContent = message;
  box.hidden = false;
}

function chapterNames(q) { return q.chapters.map(c => app.names[c] || c).join('・'); }

/* ---- トップ ---- */
function renderTop() {
  const per = chapterStats(app.records, app.questions);
  const field = byId('chapter-field');
  field.replaceChildren(field.querySelector('legend'), chapterTools());
  for (const c of app.chapters) {
    const st = per[c.slug];
    const input = el('input');
    input.type = 'checkbox';
    input.name = 'chapter';
    input.value = c.slug;
    input.checked = app.settings.chapters.includes(c.slug);
    const name = el('span', 'chapter-name', c.name);
    if (app.status[c.slug] === 'partial') name.appendChild(el('span', 'chapter-badge', '転記中'));
    const text = el('span', 'chapter-text');
    text.append(name,
      el('span', 'chapter-stat', `正答率 ${st.rate === null ? '—' : `${st.rate}%`}・解いた数 ${st.solved} / ${st.total}`));
    const label = el('label', 'option chapter-option');
    label.append(input, text);
    field.appendChild(label);
  }
  for (const r of document.querySelectorAll('input[name="mode"]')) r.checked = r.value === app.settings.mode;
  for (const r of document.querySelectorAll('input[name="order"]')) r.checked = r.value === app.settings.order;
  showOrderField();
  for (const r of document.querySelectorAll('input[name="filter"]')) r.checked = r.value === app.settings.filter;
  for (const r of document.querySelectorAll('input[name="size"]')) r.checked = r.value === String(app.settings.size);
  const all = stats(app.records, app.questions.map(q => q.id));
  byId('records-summary').textContent = `解いた問 ${all.solved} / ${all.total}・最後の答えが ○ の問 ${all.lastOk}`;
  byId('reset-open').disabled = Object.keys(app.records).length === 0;
  closeReset();
  showStartError('');
}

/* 章のチェックをまとめて付け外しするボタン（章が最大 18 並ぶため） */
function chapterTools() {
  const setAll = on => {
    for (const input of document.querySelectorAll('input[name="chapter"]')) input.checked = on;
    showStartError('');
  };
  const row = el('div', 'button-row chapter-tools');
  row.append(button('', 'すべて選ぶ', () => setAll(true)), button('', 'すべて外す', () => setAll(false)));
  return row;
}

function showStartError(message) {
  const box = byId('start-error');
  box.textContent = message;
  box.hidden = !message;
}

/* 並べ方の欄は、やり方が勉強のときだけ出す（テストはいつもランダム） */
function showOrderField() {
  const study = document.querySelector('input[name="mode"]:checked');
  byId('order-field').hidden = !study || study.value !== 'study';
}

function readSettings() {
  const checked = name => Array.from(document.querySelectorAll(`input[name="${name}"]:checked`)).map(x => x.value);
  const size = checked('size')[0];
  return normalizeSettings({ mode: checked('mode')[0], order: checked('order')[0], chapters: checked('chapter'), filter: checked('filter')[0],
    size: size === 'all' ? 'all' : Number(size) }, app.chapters.map(c => c.slug));
}

function onStart(event) {
  event.preventDefault();
  if (!document.querySelector('input[name="chapter"]:checked')) {
    showStartError('章を 1 つ以上選んでください。');
    byId('start-error').focus();
    return;
  }
  app.settings = readSettings();
  store.set(SETTINGS_KEY, app.settings);
  const why = startFromSettings();
  if (!why) return;
  showStartError(why);
  byId('start-error').focus();
}

/* 今の設定と記録から問を選んで、テストか勉強を始める（問の選び方はどちらも同じ）。出せる問が無ければ、その理由を返す（始めたら ''） */
function startFromSettings() {
  const pool = testPool(app.questions, app.settings, app.records);
  if (!pool.length) {
    return { wrong: '選んだ章に、間違えた問（最後の答えが ×）がありません。',
      unsolved: '選んだ章に、まだ解いていない問がありません。' }[app.settings.filter] || '選んだ章に問がありません。';
  }
  const ids = buildTest(pool, app.settings.size, rng, app.settings.mode === 'study' && app.settings.order === 'source');
  if (app.settings.mode === 'study') startStudy(ids);
  else startTest(ids);
  return '';
}

/* 記録を消すのは 2 段階（ブラウザの確認ダイアログは使わない） */
function openReset() {
  const n = Object.keys(app.records).length;
  byId('reset-text').textContent = `解いた記録（${n} 問分）をすべて消します。消した記録は元に戻せません。`;
  byId('reset-open').hidden = true;
  byId('reset-confirm').hidden = false;
  byId('reset-done').textContent = '';
  byId('reset-no').focus();
}

function closeReset() {
  byId('reset-open').hidden = false;
  byId('reset-confirm').hidden = true;
}

function doReset() {
  app.records = {};
  saveRecords();
  renderTop();
  byId('reset-done').textContent = '記録を消しました。';
  byId('records-heading').focus();
}

function goTop() {
  app.test = null;
  app.study = null;
  renderTop();
  byId('reset-done').textContent = '';
  showScreen('screen-top', byId('top-heading'));
}

/* テストの採点前に 1 問でも答えていれば、1 回目は確かめるだけにする（途中の答えは保存しないため）。
   勉強は 1 問ずつ記録しているので、確かめずに戻る */
function onHeaderTop() {
  const t = app.test;
  const inProgress = t && !t.graded && t.ids.some((id, i) => !isEmpty(i));
  if (inProgress && !app.leaveArmed) {
    app.leaveArmed = true;
    app.leaveArmedAt = performance.now();
    byId('to-top').textContent = '答えを捨てて戻る';
    byId('leave-note').textContent = 'まだ採点していません。もう一度押すと答えを捨ててトップへ戻ります。';
    return;
  }
  /* iPhone では素早い 2 回タップがそのまま 2 回の押下になる。1 回目の直後の押下は確かめたことにしない */
  if (inProgress && performance.now() - app.leaveArmedAt < ANSWER_GUARD_MS) return;
  goTop();
}

function disarmLeave() {
  app.leaveArmed = false;
  byId('to-top').textContent = 'トップへ戻る';
  byId('leave-note').textContent = '';
}

/* ---- 起動 ---- */
function dataOk() {
  const obj = v => v !== null && typeof v === 'object' && !Array.isArray(v);
  return typeof CHAPTERS !== 'undefined' && typeof CHAPTER_STATUS !== 'undefined' && typeof QUESTIONS !== 'undefined'
    && typeof SENTS !== 'undefined' && typeof ANSWERS !== 'undefined'
    && Array.isArray(CHAPTERS) && obj(CHAPTER_STATUS) && Array.isArray(QUESTIONS) && obj(SENTS) && obj(ANSWERS);
}

function init() {
  if (!dataOk()) {
    showFatal('問題データを読み込めませんでした。ページを読み込み直してください。');
    return;
  }
  app.chapters = CHAPTERS;
  app.names = Object.fromEntries(CHAPTERS.map(c => [c.slug, c.name]));
  app.status = CHAPTER_STATUS;
  app.questions = QUESTIONS;
  app.qById = new Map(QUESTIONS.map(q => [q.id, q]));
  app.records = loadRecords();
  app.settings = normalizeSettings(store.get(SETTINGS_KEY), CHAPTERS.map(c => c.slug));
  byId('settings-form').addEventListener('submit', onStart);
  for (const r of document.querySelectorAll('input[name="mode"]')) r.addEventListener('change', showOrderField);
  byId('to-top').addEventListener('click', onHeaderTop);
  byId('reset-open').addEventListener('click', openReset);
  byId('reset-no').addEventListener('click', () => { closeReset(); byId('reset-open').focus(); });
  byId('reset-yes').addEventListener('click', doReset);
  const empty = CHAPTERS.length === 0;
  byId('empty-note').hidden = !empty;
  byId('settings-form').hidden = empty;
  byId('records').hidden = empty;
  renderTop();
  byId('storage-note').hidden = store.usable;
  showScreen('screen-top');
}

/* 想定外のエラーで画面が止まったときに、止まったことだけは伝える */
window.addEventListener('error', () => {
  showFatal('表示中に問題が起きました。ページを読み込み直してください。');
});

init();

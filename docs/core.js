'use strict';
/* 犬猫栄養学 予想問題の純関数。
   このファイルには画面・保存・現在時刻・乱数に触れない関数だけを置く（tests/test_core.py が node でそのまま読み込んで試す）。
   乱数は呼び出し側が rng（0 以上 1 未満を返す関数）として渡す。時刻も呼び出し側が渡す。
   データの形は data/SCHEMA.md、問題データは questions.js（CHAPTERS・CHAPTER_STATUS・SENTS・ANSWERS・QUESTIONS）。 */

const TEST_SIZES = [10, 20, 'all'];
const FILTERS = ['all', 'wrong', 'unsolved'];
/* 問 ID（scripts/validate.py の QUESTION_ID_RE と同じ形） */
const RECORD_KEY_RE = /^\d{2}[LRF]-q\d{2,3}$/;
const BLANK_MARK_RE = /\{\{b:([^{}]*)\}\}/g;
const SIDE_NAMES = { L: '左', R: '右', F: '全面' };

function shuffle(list, rng) {
  const out = list.slice();
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

/* 丸数字（1〜50）。番号が無ければ ？（scripts/common.py の circled と同じ） */
function circled(n) {
  if (n === null || n === undefined) return '？';
  if (n >= 1 && n <= 20) return String.fromCharCode(0x2460 + n - 1);
  if (n >= 21 && n <= 35) return String.fromCharCode(0x3251 + n - 21);
  if (n >= 36 && n <= 50) return String.fromCharCode(0x32B1 + n - 36);
  return `(${n})`;
}

/* 比べるための形（scripts/common.py の normalize と同じ。手順は data/SCHEMA.md の「判定」）。
   古い iPhone でも動くよう、後ろ読み（lookbehind）の正規表現は使わない */
function normalize(text) {
  return String(text === null || text === undefined ? '' : text).normalize('NFKC').replace(/\s+/g, '').toLowerCase()
    .replace(/[ヶヵケ](?=月)/g, 'か')
    .replace(/[ァ-ヶ]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60))
    .replace(/[[{【「『〔〈《]/g, '(').replace(/[\]}】」』〕〉》]/g, ')')
    .replace(/~/g, '〜')
    .replace(/(\d)[-‐‑‒–—―−ー~〜](?=\d)/g, '$1〜')
    .replace(/(\d),(?=\d{3}(?!\d))/g, '$1')
    .replace(/[。.]+$/, '');
}

/* 文を、文字と空欄の並びに分ける: [{t:'text', s}, {t:'blank', ref, q, k}]。ref は「問ID.k」 */
function segments(text) {
  const src = String(text);
  const out = [];
  let last = 0;
  for (const m of src.matchAll(BLANK_MARK_RE)) {
    if (m.index > last) out.push({ t: 'text', s: src.slice(last, m.index) });
    const at = m[1].lastIndexOf('.');
    out.push({ t: 'blank', ref: m[1], q: m[1].slice(0, at), k: Number(m[1].slice(at + 1)) });
    last = m.index + m[0].length;
  }
  if (last < src.length) out.push({ t: 'text', s: src.slice(last) });
  return out;
}

/* 解説の文: 空欄を答えで埋める。ownId の問の空欄は own: true（画面で強調する） */
function fillParts(text, answers, ownId) {
  return segments(text).map(p => (p.t === 'text' ? p
    : { t: 'ans', s: answers && answers[p.ref] !== undefined ? answers[p.ref] : '？', k: p.k, own: p.q === ownId }));
}

/* 「PDF 7 ページ（左）」（scripts/common.py の where_label と同じ） */
function whereLabel(page, side) {
  return `PDF ${page} ページ（${SIDE_NAMES[side] || side}）`;
}

/* 空欄の答えとして認める形（normalize 済み）。答え・別表記と、unit があればそれぞれに単位を付けた形 */
function acceptedOf(blank) {
  const base = [blank.answer].concat(blank.also || []);
  const forms = base.map(normalize);
  if (blank.unit) for (const a of base) forms.push(normalize(a + blank.unit));
  return forms;
}

/* 正解の文（○×・選択問題） */
function answerLabel(q) {
  if (q.kind === 'tf') return q.answer ? '○' : '×';
  if (q.kind === 'choice') {
    const c = q.choices.find(x => x.k === q.answer);
    return c ? `${c.k} ${c.t}` : String(q.answer);
  }
  return q.blanks.map(b => `${circled(b.k)} ${b.answer}`).join('　');
}

/* 解答の初期値。fill は欄ごとの文字、choice は記号、tf は true / false。未入力は '' か null */
function emptyAnswer(q) {
  return q.kind === 'fill' ? q.blanks.map(() => '') : null;
}

/* すべての欄に答えたか（fill は全欄に文字がある） */
function isAnswered(q, answer) {
  if (q.kind === 'fill') return Array.isArray(answer) && q.blanks.every((b, i) => normalize(answer[i]) !== '');
  if (q.kind === 'tf') return answer === true || answer === false;
  return typeof answer === 'string' && q.choices.some(c => c.k === answer);
}

/* fill の採点（欄ごと）。順不同の組は組の中で入れ替えても ○。同じ答えを 2 つの欄に入れても ○ は 1 つ */
function gradeFill(q, inputs) {
  const given = q.blanks.map((b, i) => normalize(Array.isArray(inputs) ? inputs[i] : ''));
  const res = q.blanks.map((b, i) => ({ k: b.k, ok: false, empty: given[i] === '', accepted: false }));
  const grouped = new Set((q.groups || []).flat());
  q.blanks.forEach((b, i) => {
    if (!grouped.has(b.k) && !res[i].empty) res[i].ok = acceptedOf(b).includes(given[i]);
  });
  for (const g of q.groups || []) {
    const idx = g.map(k => q.blanks.findIndex(b => b.k === k));
    const left = idx.map(i => acceptedOf(q.blanks[i]));
    idx.forEach((i, pos) => {
      if (res[i].empty) return;
      /* まず自分の位置の答え、無ければ組のまだ使っていない答えから探す */
      const at = left[pos] && left[pos].includes(given[i]) ? pos : left.findIndex(acc => acc && acc.includes(given[i]));
      if (at < 0) return;
      left[at] = null;
      res[i].ok = true;
    });
  }
  return res;
}

/* 1 問の採点。blanks は欄ごとの ○×（○× と選択問題は 1 つ）。empty は未入力の欄があるか */
function gradeQuestion(q, answer) {
  let blanks;
  if (q.kind === 'fill') blanks = gradeFill(q, answer);
  else {
    const empty = !isAnswered(q, answer);
    blanks = [{ k: null, ok: !empty && answer === q.answer, empty, accepted: false }];
  }
  return { id: q.id, ok: blanks.every(b => b.ok), empty: blanks.some(b => b.empty), blanks };
}

/* テストの採点。questions は出題した問（画面の順）、answers はそれぞれの解答 */
function gradeTest(questions, answers) {
  const results = questions.map((q, i) => gradeQuestion(q, answers[i]));
  return { total: results.length, correct: results.filter(r => r.ok).length,
    unanswered: results.filter(r => r.empty).length, results };
}

/* 「合っていた」を入れた後の ○×（自動の ○ か、本人が直した欄だけなら ○） */
function isQuestionOk(result) {
  return result.blanks.every(b => b.ok || b.accepted);
}

/* × の欄（未入力を除く）に「合っていた」を付ける・外す。元の result は書き換えない。直せない欄なら同じものを返す */
function acceptBlank(result, k, on) {
  const at = result.blanks.findIndex(b => b.k === k);
  const b = result.blanks[at];
  if (at < 0 || k === null || b.ok || b.empty) return result;
  const blanks = result.blanks.slice();
  blanks[at] = Object.assign({}, b, { accepted: on === true });
  return Object.assign({}, result, { blanks });
}

/* ---- 解答の記録 ----
   形: { "<問ID>": { n: 解いた回数, ok: ○ だった回数, last: 最後が ○ か, at: 最後に解いた時刻（ミリ秒） } } */
function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function isRecordOk(r) {
  return isPlainObject(r)
    && Number.isInteger(r.n) && r.n >= 1
    && Number.isInteger(r.ok) && r.ok >= 0 && r.ok <= r.n
    && typeof r.last === 'boolean'
    && Number.isFinite(r.at) && r.at >= 0
    && Object.keys(r).length === 4;
}

/* 保存してあった記録を、使えるもの（good）と形の違うもの（bad）に分ける。bad は捨てずに呼び出し側が退避する。
   全体がオブジェクトでなければ、全体を 1 件の bad にする（何も保存されていない null・undefined は空） */
function splitRecords(raw) {
  const good = {};
  if (raw === null || raw === undefined) return { good, bad: [] };
  if (!isPlainObject(raw)) return { good, bad: [raw] };
  const bad = [];
  for (const key of Object.keys(raw)) {
    if (RECORD_KEY_RE.test(key) && isRecordOk(raw[key])) {
      const r = raw[key];
      good[key] = { n: r.n, ok: r.ok, last: r.last, at: r.at };
    } else {
      bad.push({ id: key, value: raw[key] });
    }
  }
  return { good, bad };
}

function recordOf(records, id) {
  return records && Object.prototype.hasOwnProperty.call(records, id) ? records[id] : null;
}

/* 最後が × の問か（一度も解いていない問は含めない） */
function isWrong(records, id) {
  const r = recordOf(records, id);
  return r !== null && r.last === false;
}

/* 1 問の解答を足した新しい記録を返す（元の records は書き換えない） */
function recordAnswer(records, id, correct, at) {
  const prev = recordOf(records, id);
  const next = Object.assign({}, records);
  next[id] = { n: (prev ? prev.n : 0) + 1, ok: (prev ? prev.ok : 0) + (correct ? 1 : 0), last: correct === true, at };
  return next;
}

/* 「合っていた」で全欄 ○ になった問の記録。graded は採点した直後の記録。
   ok を 1 足して last を true にする（解いた回数 n と時刻 at は変えない）。○ でなくなったら graded に戻す */
function overrideRecord(graded, nowOk) {
  if (!nowOk || graded.last) return Object.assign({}, graded);
  return { n: graded.n, ok: Math.min(graded.n, graded.ok + 1), last: true, at: graded.at };
}

/* records の id の記録を rec に置き換えた新しい記録 */
function withRecord(records, id, rec) {
  const next = Object.assign({}, records);
  next[id] = rec;
  return next;
}

/* 集計。ids は今のデータにある問 ID（データに無い ID の記録は数えない）。rate は最後が ○ の割合（％・整数）。解いた問が 0 なら null */
function stats(records, ids) {
  let solved = 0, lastOk = 0;
  for (const id of ids) {
    const r = recordOf(records, id);
    if (!r) continue;
    solved += 1;
    if (r.last) lastOk += 1;
  }
  return { total: ids.length, solved, lastOk, wrong: solved - lastOk, rate: solved ? Math.round((lastOk / solved) * 100) : null };
}

/* 章ごとの集計 { slug: stats }。2 つの章に入る問（○× 問題）は両方に数える */
function chapterStats(records, questions) {
  const ids = {};
  for (const q of questions) for (const c of q.chapters) (ids[c] = ids[c] || []).push(q.id);
  const out = {};
  for (const slug of Object.keys(ids)) out[slug] = stats(records, ids[slug]);
  return out;
}

/* 出題の候補（問 ID の配列）。opts = { chapters, filter: 'all'|'wrong'|'unsolved' } */
function testPool(questions, opts, records) {
  return questions
    .filter(q => q.chapters.some(c => opts.chapters.includes(c)))
    .filter(q => opts.filter !== 'wrong' || isWrong(records, q.id))
    .filter(q => opts.filter !== 'unsolved' || recordOf(records, q.id) === null)
    .map(q => q.id);
}

/* テストの出題（問 ID の配列）。重複なし・無作為に size 問（'all' なら全部）。足りなければある分だけ */
function buildTest(pool, size, rng) {
  const all = shuffle(pool, rng);
  return size === 'all' ? all : all.slice(0, size);
}

/* ブラウザに保存してあった設定を読み直す。形の違う項目は既定値に戻す。slugs は出題できる章。章の選択が空・不正なら全部 */
function normalizeSettings(raw, slugs) {
  const s = isPlainObject(raw) ? raw : {};
  const chosen = Array.isArray(s.chapters) ? slugs.filter(c => s.chapters.includes(c)) : [];
  return {
    chapters: chosen.length ? chosen : slugs.slice(),
    filter: FILTERS.includes(s.filter) ? s.filter : 'all',
    size: TEST_SIZES.includes(s.size) ? s.size : 10,
  };
}

/* 入力欄で Enter を押したとき、次へ進めてよいか。日本語変換の確定の Enter（isComposing・keyCode 229）は進めない */
function isCommitEnter(ev) {
  return !!ev && ev.key === 'Enter' && ev.isComposing !== true && ev.keyCode !== 229;
}

if (typeof module !== 'undefined') {
  module.exports = {
    TEST_SIZES, FILTERS, shuffle, circled, normalize, segments, fillParts, whereLabel, acceptedOf, answerLabel,
    emptyAnswer, isAnswered, gradeFill, gradeQuestion, gradeTest, isQuestionOk, acceptBlank, isRecordOk, splitRecords,
    isWrong, recordAnswer, overrideRecord, withRecord, stats, chapterStats, testPool, buildTest, normalizeSettings,
    isCommitEnter,
  };
}

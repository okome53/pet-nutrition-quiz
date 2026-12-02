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

/* 順不同の組の当てはめ。given は欄ごとの入力（normalize 済み）、cands は候補ごとの認める形。
   1 つの候補は 1 つの欄にしか当てず、入力と候補の対応が最大になるように当てる（前から順に当てて取りこぼさないよう、
   先に当てた欄を別の候補へ付け替えられるか探す）。返すのは欄ごとの ○× */
function matchGroup(given, cands) {
  const owner = cands.map(() => -1);
  const place = (i, seen) => cands.some((forms, c) => {
    if (seen[c] || !forms.includes(given[i])) return false;
    seen[c] = true;
    if (owner[c] >= 0 && !place(owner[c], seen)) return false;
    owner[c] = i;
    return true;
  });
  return given.map((g, i) => g !== '' && place(i, cands.map(() => false)));
}

/* fill の採点（欄ごと）。順不同の組は組の中で入れ替えても ○。組の追加の正解（extra）も組の候補に入る。
   同じ答えを 2 つの欄に入れても ○ は 1 つ */
function gradeFill(q, inputs) {
  const given = q.blanks.map((b, i) => normalize(Array.isArray(inputs) ? inputs[i] : ''));
  const res = q.blanks.map((b, i) => ({ k: b.k, ok: false, empty: given[i] === '', accepted: false }));
  const grouped = new Set((q.groups || []).flat());
  q.blanks.forEach((b, i) => {
    if (!grouped.has(b.k) && !res[i].empty) res[i].ok = acceptedOf(b).includes(given[i]);
  });
  (q.groups || []).forEach((g, gi) => {
    const idx = g.map(k => q.blanks.findIndex(b => b.k === k));
    const cands = idx.map(i => acceptedOf(q.blanks[i])).concat(extrasOf(q, gi + 1).map(acceptedOf));
    matchGroup(idx.map(i => given[i]), cands).forEach((ok, pos) => { res[idx[pos]].ok = ok; });
  });
  return res;
}

/* 組（groups の番号。1 から）の追加の正解 */
function extrasOf(q, group) {
  return (q.extra || []).filter(x => x.group === group);
}

/* 組の追加の正解がある組の説明（解説に出す）。「①②③ は順不同。次の 5 つのうち、どの 3 つを書いても正解: 代謝・…」 */
function groupNotes(q) {
  return (q.groups || []).map((g, gi) => {
    const extra = extrasOf(q, gi + 1);
    if (!extra.length) return null;
    const all = g.map(k => q.blanks.find(b => b.k === k).answer).concat(extra.map(x => x.answer));
    return `${g.map(k => circled(k)).join('')} は順不同。次の ${all.length} つのうち、どの ${g.length} つを書いても正解: ${all.join('・')}`;
  }).filter(Boolean);
}

/* 1 つの問の答えとして認める形（normalize 済み）。前後の文で伏せる語は testForms がテストの全問分をまとめる */
function answerForms(q) {
  return q.kind === 'fill' ? q.blanks.concat(q.extra || []).flatMap(acceptedOf) : [];
}

/* 同じテストに出るすべての問の答えの形。解く画面の前後の文では、これを全部伏せる（ほかの問の答えも見せない） */
function testForms(questions) {
  return Array.from(new Set(questions.flatMap(answerForms)));
}

/* 解く画面の前後の文で伏せる語。同じテストの答え（all）のうち、同じ画面の見出しか問の文（shown）にそのまま見えている語は伏せない。
   今の問の答え（own）は、見えていても必ず伏せる */
function screenForms(all, own, shown) {
  const seen = shown.map(normalize).join('\u0000');
  const keep = new Set(own);
  return all.filter(f => keep.has(f) || !seen.includes(f));
}

/* 形容詞の終わりの活用。長いものから当てる */
const ADJ_ENDINGS = ['くなかった', 'くなく', 'くない', 'かった', 'ければ', 'くて', 'さ', 'い', 'く'];

/* 終わりの活用だけが違う形も同じ語とみなす（「溶けにくく」→「溶けにくい」「溶けにくさ」など）。
   漢字を含む語で、形容詞の活用で終わるものだけ広げる（かなだけの語・漢字で終わる語は広げない） */
function inflectForms(form) {
  const end = ADJ_ENDINGS.find(e => form.endsWith(e) && form.length > e.length);
  if (!end) return [form];
  const stem = form.slice(0, -end.length);
  if (!/[\u4e00-\u9fff々]/.test(stem)) return [form];
  return [form].concat(ADJ_ENDINGS.map(e => stem + e));
}

/* 前後の文で text[i] から始まる、伏せる語（forms）の終わりの位置。無ければ i。
   一番長いものを選び、末尾の句点・空白は伏せない。数・英字の語の一部（すぐ前・すぐ後が数字／英字）は伏せない（「16」の中の「6」、「kcal」の中の「k」） */
function maskEnd(text, i, forms, longest) {
  const prev = i > 0 ? normalize(text[i - 1]) : '';
  const head = normalize(text[i]);
  if (head === '' || (/\d/.test(head) && /\d$/.test(prev)) || (/[a-z]/.test(head) && /[a-z]$/.test(prev))) return i;
  /* 元の文字数は normalize の後と違いうる（空白・3 桁区切りで長く、「㎏」などで短く）ので、長めの範囲から探す */
  // SIMPLIFIED(2026-12-02): 探すのは答えの長さの 2 倍＋2 文字まで（語の中の空白・区切りが答えの長さを超えると伏せ漏れる） — 引き上げ条件: 伏せ漏れが 1 件でも見つかったら、normalize が元の文字の位置の対応を返す形にして一度で探す
  for (let j = Math.min(text.length, i + longest * 2 + 2); j > i; j--) {
    const form = normalize(text.slice(i, j));
    if (!forms.has(form)) continue;
    while (j - 1 > i && normalize(text.slice(i, j - 1)) === form) j -= 1;
    const next = j < text.length ? normalize(text[j]) : '';
    const joined = (/\d$/.test(form) && /^\d/.test(next)) || (/[a-z]$/.test(form) && /^[a-z]/.test(next));
    if (!joined) return j;
  }
  return i;
}

/* 前後の文の、答え（forms と、その活用だけが違う形）を伏せた並び: [{t:'text', s}, {t:'mask'}] */
function maskAnswers(text, forms) {
  const src = String(text);
  const want = new Set(forms.filter(f => f !== '').flatMap(inflectForms));
  const longest = Math.max(0, ...Array.from(want, f => f.length));
  const out = [];
  let plain = '';
  for (let i = 0; i < src.length;) {
    const end = want.size ? maskEnd(src, i, want, longest) : i;
    if (end > i) {
      if (plain) out.push({ t: 'text', s: plain });
      out.push({ t: 'mask' });
      plain = '';
      i = end;
    } else {
      plain += src[i];
      i += 1;
    }
  }
  if (plain) out.push({ t: 'text', s: plain });
  return out;
}

/* 解く画面の前後の文: ほかの問の空欄を答えで埋めた全文から、forms（解く画面では同じテストのすべての問の答え）を伏せる */
function contextParts(text, answers, forms) {
  return maskAnswers(fillParts(text, answers, null).map(p => p.s).join(''), forms);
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
    emptyAnswer, isAnswered, matchGroup, gradeFill, extrasOf, groupNotes, answerForms, testForms, screenForms, inflectForms, maskAnswers, contextParts,
    gradeQuestion, gradeTest, isQuestionOk, acceptBlank, isRecordOk, splitRecords, isWrong, recordAnswer, overrideRecord,
    withRecord, stats, chapterStats, testPool, buildTest, normalizeSettings, isCommitEnter,
  };
}

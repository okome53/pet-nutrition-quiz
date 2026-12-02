"""docs/core.js の純関数を node で動かして確かめる（pet-exam-quiz の tests/test_core.py の run_core と同じ仕組み）。

core.js をそのまま読み込み、式を評価した値を JSON で受け取る。node が無い環境では飛ばす。
"""

from __future__ import annotations

import json
from itertools import combinations, permutations
from pathlib import Path

import pytest

from common import normalize
from conftest import DOCS, run_js

CORE_PATH = DOCS / "core.js"
# 純関数のファイルに置かないもの（DOM・保存・現在時刻・乱数・タイマー）。コメントにも書かない
IMPURE_WORDS = ("document", "window", "localStorage", "Date.now", "new Date", "Math.random", "setInterval", "setTimeout")
SEEDED = "(seed => { let s = seed; return () => (s = (s * 16807) % 2147483647) / 2147483647; })"

FILL = {"id": "03L-q01", "kind": "fill", "chapters": ["s6"], "groups": [],
        "blanks": [{"k": 1, "answer": "10", "also": [], "unit": "%"},
                   {"k": 2, "answer": "総合栄養食", "also": ["そうごうえいようしょく"], "unit": None}]}
GROUP = {"id": "03L-q03", "kind": "fill", "chapters": ["s1"], "groups": [[1, 2, 3]],
         "blanks": [{"k": 1, "answer": "炭水化物", "also": [], "unit": None},
                    {"k": 2, "answer": "タンパク質", "also": [], "unit": None},
                    {"k": 3, "answer": "脂質", "also": [], "unit": None}]}
RANGE = {"id": "06R-q05", "kind": "fill", "chapters": ["s10"], "groups": [],
         "blanks": [{"k": 1, "answer": "6〜7", "also": [], "unit": "か月"}]}
TF = {"id": "01L-q01", "kind": "tf", "chapters": ["s17", "s18"], "answer": False}
CHOICE = {"id": "15R-q02", "kind": "choice", "chapters": ["s11"], "choices": [{"k": "A", "t": "ヒト"}, {"k": "B", "t": "犬"}],
          "answer": "B"}


def run_core(tmp_path: Path, expr: str):
    return json.loads(run_js(tmp_path, [CORE_PATH.read_text(encoding="utf-8"), f"console.log(JSON.stringify({expr}));"]))


def js(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def test_core_is_pure() -> None:
    core = CORE_PATH.read_text(encoding="utf-8")
    assert [w for w in IMPURE_WORDS if w in core] == []


def test_segments_and_fill_parts(tmp_path: Path) -> None:
    got = run_core(tmp_path, "[segments('水分が（{{b:03L-q01.1}}）%以下{{b:03L-q01.2}}'), segments('印なし'),"
                             " fillParts('（{{b:03L-q01.1}}）と{{b:03L-q09.1}}', {'03L-q01.1': '10'}, '03L-q01')]")
    assert got[0] == [{"t": "text", "s": "水分が（"}, {"t": "blank", "ref": "03L-q01.1", "q": "03L-q01", "k": 1},
                      {"t": "text", "s": "）%以下"}, {"t": "blank", "ref": "03L-q01.2", "q": "03L-q01", "k": 2}]
    assert got[1] == [{"t": "text", "s": "印なし"}]
    assert got[2] == [{"t": "text", "s": "（"}, {"t": "ans", "s": "10", "k": 1, "own": True}, {"t": "text", "s": "）と"},
                      {"t": "ans", "s": "？", "k": 1, "own": False}]


@pytest.mark.parametrize(("q", "inputs", "oks", "empties"), [
    (FILL, ["10", "総合栄養食"], [True, True], [False, False]),
    (FILL, ["", "   "], [False, False], [True, True]),                         # 空・空白だけは未入力で ×
    (FILL, ["１０", "そうごうえいようしょく"], [True, True], [False, False]),    # 全角数字・読みの別表記
    (FILL, ["10%", "ソウゴウエイヨウショク"], [True, True], [False, False]),     # 単位つき・カタカナ
    (FILL, ["10 ％", "総合栄養食。"], [True, True], [False, False]),            # 全角の単位・末尾の句点
    (FILL, ["100", "総合"], [False, False], [False, False]),
    (RANGE, ["6-7"], [True], [False]),                                         # 〜 と -
    (RANGE, ["6ー7ヶ月"], [True], [False]),                                    # かな入力の ー・ヶ月
    (GROUP, ["脂質", "炭水化物", "たんぱく質"], [True, True, True], [False, False, False]),   # 順不同
    (GROUP, ["脂質", "脂質", "炭水化物"], [True, False, True], [False, False, False]),       # 二重入力は 1 つだけ ○
    (GROUP, ["脂質", "", "ビタミン"], [True, False, False], [False, True, False]),
])
def test_grade_fill(tmp_path: Path, q: dict, inputs: list[str], oks: list[bool], empties: list[bool]) -> None:
    got = run_core(tmp_path, f"gradeQuestion({js(q)}, {js(inputs)})")
    assert [b["ok"] for b in got["blanks"]] == oks
    assert [b["empty"] for b in got["blanks"]] == empties
    assert got["ok"] is all(oks) and got["empty"] is any(empties)


def test_match_group_finds_the_largest_assignment(tmp_path: Path) -> None:
    """前から順に当てると取りこぼす並び（欄 1 の入力が、欄 2 の入力しか当てられない候補を先に取る）でも全部 ○。
    1 つの候補は 1 つの欄にだけ当てる"""
    got = run_core(tmp_path, "[matchGroup(['b', 'a'], [['a', 'b'], ['b']]), matchGroup(['a', 'a'], [['a'], ['b']]),"
                             " matchGroup(['', 'b'], [['a'], ['b']])]")
    assert got == [[True, True], [True, False], [False, True]]


TAMPAKU_ALL = ["代謝", "免疫", "栄養素と酸素の輸送", "体液浸透圧", "酸塩基平衡"]


def test_04r_q03_any_three_of_five(tmp_path: Path, real_build: dict) -> None:
    """04R-q03「タンパク質の役割のうち 3 つ」: 5 つの候補のどの 3 つを、どの順に書いても全欄 ○。読みのひらがな・カタカナも ○。
    同じ語を 2 つの欄に書いても ○ は 1 つ。候補にない語は ×"""
    q = next(q for q in real_build["QUESTIONS"] if q["id"] == "04R-q03")
    assert q["groups"] == [[1, 2, 3]] and [x["answer"] for x in q["extra"]] == TAMPAKU_ALL[3:]
    assert [x["also"] for x in q["extra"]] == [["たいえきしんとうあつ"], ["さんえんきへいこう"]]
    assert q["unsure"] is True   # 「酸塩基平衡」の 3 文字目の読み（要確認）が、解説の「要確認」の札になる
    tries = [list(p) for c in combinations(TAMPAKU_ALL, 3) for p in permutations(c)]
    got = run_core(tmp_path, f"""(() => {{ const q = {js(q)};
      return [{js(tries)}.map(a => gradeQuestion(q, a).ok),
        [['タイエキシントウアツ', 'さんえんきへいこう', 'めんえき'], ['体液浸透圧', '体液浸透圧', '代謝'],
         ['酸塩基平衡', '免疫', '筋肉'], ['酸塩差平衡', '代謝', '免疫']].map(a => gradeQuestion(q, a).blanks.map(b => b.ok)),
        groupNotes(q)]; }})()""")
    assert len(got[0]) == 60 and all(got[0])
    assert got[1] == [[True, True, True], [True, False, True], [True, True, False], [False, True, True]]
    assert got[2] == ["①②③ は順不同。次の 5 つのうち、どの 3 つを書いても正解: " + "・".join(TAMPAKU_ALL)]


FORMS = js({"kind": "fill", "blanks": FILL["blanks"]})


@pytest.mark.parametrize(("text", "want"), [
    ("水分は１０％以下", [{"t": "text", "s": "水分は"}, {"t": "mask"}, {"t": "text", "s": "以下"}]),   # 全角・単位つき
    ("ソウゴウエイヨウショクを与える", [{"t": "mask"}, {"t": "text", "s": "を与える"}]),              # 別表記（読み）のカタカナ
    ("総合 栄養食。と総合栄養食", [{"t": "mask"}, {"t": "text", "s": "。と"}, {"t": "mask"}]),          # 空白入り・末尾の句点は残す
    ("100gと110と10g", [{"t": "text", "s": "100gと110と"}, {"t": "mask"}, {"t": "text", "s": "g"}]),   # 数の一部は伏せない
    ("答えの無い文", [{"t": "text", "s": "答えの無い文"}]),
])
def test_mask_answers(tmp_path: Path, text: str, want: list) -> None:
    assert run_core(tmp_path, f"maskAnswers({js(text)}, answerForms({FORMS}))") == want


@pytest.mark.parametrize("text", ["水溶性はB 群", "水溶性はB\u3000 \u3000 群"])   # 2 つ目は「B」から「群」まで 6 文字
def test_mask_answers_finds_spaced_short_answers(tmp_path: Path, text: str) -> None:
    """別表記の無い短い答え（B群）が、前後の文に空白を挟んで書かれていても伏せる（探す範囲の端: 答えの長さの 2 倍＋2 文字）"""
    q = {"kind": "fill", "blanks": [{"k": 1, "answer": "B群", "also": [], "unit": None}]}
    assert run_core(tmp_path, f"maskAnswers({js(text)}, answerForms({js(q)}))") == [{"t": "text", "s": "水溶性は"}, {"t": "mask"}]


def test_context_parts_hide_group_extra(tmp_path: Path) -> None:
    """組の追加の正解（extra）も今の問の答えなので、前後の文に入っていれば伏せる"""
    q = {"kind": "fill", "groups": [[1, 2]], "blanks": [{"k": 1, "answer": "代謝", "also": [], "unit": None},
                                                       {"k": 2, "answer": "免疫", "also": [], "unit": None}],
         "extra": [{"group": 1, "answer": "体液浸透圧", "also": ["たいえきしんとうあつ"]}]}
    got = run_core(tmp_path, f"contextParts('役割は体液浸透圧の維持', {{}}, answerForms({js(q)}))")
    assert got == [{"t": "text", "s": "役割は"}, {"t": "mask"}, {"t": "text", "s": "の維持"}]


def test_real_data_context_leaves_no_current_answer(tmp_path: Path, real_build: dict) -> None:
    """実データの全問: 解く画面の前後の文（伏せた後）に、今の問の答えの形が残っていない。
    残してよいのは数の一部（すぐ前かすぐ後が数字）だけ"""
    got = run_core(tmp_path, f"""(() => {{ const D = {js(real_build)};
      return D.QUESTIONS.filter(q => q.kind === 'fill').map(q => [q.id, answerForms(q),
        q.before.concat(q.after).map(sid => contextParts(D.SENTS[sid].text, D.ANSWERS, answerForms(q))
          .map(p => (p.t === 'mask' ? '\u0000' : p.s)).join(''))]); }})()""")
    left = []
    for qid, forms, texts in got:
        for text in texts:
            norm = normalize(text)
            for form in set(forms):
                at = norm.find(form)
                while form and at >= 0:
                    end = at + len(form)
                    in_number = (form[0].isdigit() and at > 0 and norm[at - 1].isdigit()) or \
                        (form[-1].isdigit() and end < len(norm) and norm[end].isdigit())
                    if not in_number:
                        left.append((qid, form, text))
                    at = norm.find(form, at + 1)
    assert sum(len(texts) for _, _, texts in got) > 30   # 前後の文のある問が実データにそろっていること
    assert left == []


def test_context_parts_fill_other_blanks_and_hide_the_current_answers(tmp_path: Path) -> None:
    """前後の文はほかの問の空欄を答えで埋めた全文。今の問の答えは、埋めた答えの中にあっても伏せる。○× と選択問題は伏せる語が無い"""
    got = run_core(tmp_path, f"""[contextParts('（{{{{b:03L-q02.1}}}}）と（{{{{b:03L-q03.1}}}}）を与える',
      {{'03L-q02.1': '保存', '03L-q03.1': '総合栄養食'}}, answerForms({FORMS})), answerForms({js(TF)}), answerForms({js(CHOICE)})]""")
    assert got[0] == [{"t": "text", "s": "（保存）と（"}, {"t": "mask"}, {"t": "text", "s": "）を与える"}]
    assert got[1] == [] and got[2] == []


def test_inflect_forms(tmp_path: Path) -> None:
    """活用だけが違う形を足すのは、漢字を含み形容詞の活用で終わる語だけ"""
    got = run_core(tmp_path, "['溶けにくく', '溶けやすい', '少ない', 'はい', '総合栄養食', 'B群'].map(inflectForms)")
    assert "溶けにくい" in got[0] and "溶けにくく" in got[0]
    assert "溶けやすく" in got[1]
    assert "少なく" in got[2]
    assert got[3:] == [["はい"], ["総合栄養食"], ["B群"]]


def test_mask_answers_hides_other_inflections(tmp_path: Path) -> None:
    """06R-q02 の形: 答え「溶けにくく」「溶けやすい」に対し、前後の文の「溶けやすく」「溶けにくい」も伏せる"""
    q = {"kind": "fill", "blanks": [{"k": 1, "answer": "溶けにくく", "also": [], "unit": None},
                                    {"k": 2, "answer": "溶けやすい", "also": [], "unit": None}]}
    got = run_core(tmp_path, f"maskAnswers('水に溶けやすく、油脂には溶けにくい', answerForms({js(q)}))")
    assert got == [{"t": "text", "s": "水に"}, {"t": "mask"}, {"t": "text", "s": "、油脂には"}, {"t": "mask"}]


def test_mask_answers_skip_letters_inside_words(tmp_path: Path) -> None:
    """1 文字の英字の答え（ビタミン K）は、kcal・kg の中の字を伏せない。独立した K は伏せる"""
    q = {"kind": "fill", "blanks": [{"k": 1, "answer": "K", "also": [], "unit": None}]}
    got = run_core(tmp_path, f"maskAnswers('463kcal、15㎏、ビタミンK', answerForms({js(q)}))")
    assert got == [{"t": "text", "s": "463kcal、15㎏、ビタミン"}, {"t": "mask"}]


def test_real_data_vitamin_pair_masked(tmp_path: Path, real_build: dict) -> None:
    """実データの 06R-q02・q03: 前後の文に「溶け」の後ろの活用が見えたまま残らない"""
    got = run_core(tmp_path, f"""(() => {{ const D = {js(real_build)};
      return ['06R-q02', '06R-q03'].map(id => {{ const q = D.QUESTIONS.find(x => x.id === id);
        return q.before.concat(q.after).map(sid => contextParts(D.SENTS[sid].text, D.ANSWERS, answerForms(q))
          .map(p => (p.t === 'mask' ? '＿' : p.s)).join('')); }}); }})()""")
    texts = [t for ts in got for t in ts]
    assert texts, "06R-q02・q03 に前後の文がある"
    assert not any(w in t for t in texts for w in ("溶けにく", "溶けやす", "とけにく", "とけやす"))


def test_real_data_context_hides_inflections_of_the_current_answer(tmp_path: Path, real_build: dict) -> None:
    """実データの全問: 解く画面の前後の文に、今の問の答えの形も、活用だけが違う形も残らない（数・英字の語の一部を除く）。
    前後の文には、ほかの問の答えが埋めたまま見えている（伏せるのは今の問の答えだけ）"""
    got = run_core(tmp_path, f"""(() => {{ const D = {js(real_build)};
      return D.QUESTIONS.filter(q => q.kind === 'fill').map(q => [answerForms(q).flatMap(inflectForms).map(normalize),
        q.before.concat(q.after).map(sid => [contextParts(D.SENTS[sid].text, D.ANSWERS, answerForms(q))
          .map(p => (p.t === 'mask' ? '\u0000' : p.s)).join(''), fillParts(D.SENTS[sid].text, D.ANSWERS, null)
          .filter(p => p.t === 'ans').map(p => p.s)])]); }})()""")
    left, shown_others = [], 0
    for forms, contexts in got:
        for text, filled in contexts:
            norm = normalize(text)
            shown_others += sum(1 for a in filled if a in text)
            for form in set(forms):
                at = norm.find(form)
                while form and at >= 0:
                    end = at + len(form)
                    in_word = any(f(form[0]) and at > 0 and f(norm[at - 1]) or f(form[-1]) and end < len(norm) and f(norm[end])
                                  for f in (str.isdigit, lambda c: "a" <= c <= "z"))
                    if not in_word:
                        left.append((form, text))
                    at = norm.find(form, at + 1)
    assert left == []
    assert shown_others > 0   # ほかの問の空欄を埋めた答えが、伏せられずに前後の文に残っている


def test_grade_tf_and_choice(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"[[false, true, null].map(a => gradeQuestion({js(TF)}, a).ok),"
                             f" ['B', 'A', null, 'Z'].map(a => gradeQuestion({js(CHOICE)}, a)),"
                             f" [answerLabel({js(TF)}), answerLabel({js(CHOICE)})]]")
    assert got[0] == [True, False, False]
    assert [r["ok"] for r in got[1]] == [True, False, False, False]
    assert [r["empty"] for r in got[1]] == [False, False, True, True]
    assert got[2] == ["×", "B 犬"]


def test_grade_test_counts_unanswered_as_wrong(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"gradeTest([{js(FILL)}, {js(TF)}, {js(CHOICE)}], [['10', ''], null, 'B'])")
    assert (got["total"], got["correct"], got["unanswered"]) == (3, 1, 2)
    assert [r["ok"] for r in got["results"]] == [False, False, True]


def test_is_answered(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"[isAnswered({js(FILL)}, ['10', '']), isAnswered({js(FILL)}, ['10', 'x']),"
                             f" isAnswered({js(TF)}, false), isAnswered({js(TF)}, null), isAnswered({js(CHOICE)}, 'C'),"
                             f" emptyAnswer({js(FILL)}), emptyAnswer({js(TF)})]")
    assert got == [False, True, True, False, False, ["", ""], None]


def test_accept_blank_only_for_wrong_filled_blanks(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"""(() => {{
      const r = gradeQuestion({js(FILL)}, ['10', 'そうごう栄養']);
      const r2 = gradeQuestion({js(FILL)}, ['', 'そうごう栄養']);
      const on = acceptBlank(r, 2, true);
      return [isQuestionOk(r), isQuestionOk(on), r.blanks[1].accepted, isQuestionOk(acceptBlank(on, 2, false)),
              acceptBlank(r, 1, true) === r, isQuestionOk(acceptBlank(r2, 2, true)), acceptBlank(r2, 1, true) === r2];
    }})()""")
    # 元の結果は書き換えない・○ の欄と未入力の欄は直せない・未入力が残る問は ○ にならない
    assert got == [False, True, False, False, True, False, True]


def test_override_keeps_the_count_and_can_be_undone(tmp_path: Path) -> None:
    got = run_core(tmp_path, """(() => {
      let rec = recordAnswer({}, '03L-q01', true, 100);
      rec = recordAnswer(rec, '03L-q01', false, 200);
      const graded = rec['03L-q01'];
      const on = withRecord(rec, '03L-q01', overrideRecord(graded, true));
      const off = withRecord(on, '03L-q01', overrideRecord(graded, false));
      const already = overrideRecord({ n: 1, ok: 1, last: true, at: 5 }, true);
      return [graded, on['03L-q01'], off['03L-q01'], rec['03L-q01'], already];
    })()""")
    graded, on, off, original, already = got
    assert graded == {"n": 2, "ok": 1, "last": False, "at": 200}
    assert on == {"n": 2, "ok": 2, "last": True, "at": 200}     # 解いた回数と時刻は変えない
    assert off == graded and original == graded                  # 取り消すと採点直後に戻る・元は書き換えない
    assert already == {"n": 1, "ok": 1, "last": True, "at": 5}   # 自動で ○ の問は足さない


GOOD = {"n": 2, "ok": 1, "last": True, "at": 1700000000000}


@pytest.mark.parametrize(("raw", "good_keys", "bad_count"), [
    ("null", [], 0),
    ("undefined", [], 0),
    (js({"03L-q01": GOOD, "14R-q101": GOOD}), ["03L-q01", "14R-q101"], 0),
    ("'{壊れた JSON'", [], 1),
    ("[1, 2]", [], 1),
    (js({"03L-q01": GOOD, "3": GOOD, "03L-s01": GOOD, "03X-q01": GOOD}), ["03L-q01"], 3),
    (js({"03L-q01": {**GOOD, "ok": 3}}), [], 1),
    (js({"03L-q01": {**GOOD, "last": "true"}}), [], 1),
    (js({"03L-q01": {**GOOD, "extra": 1}}), [], 1),
])
def test_split_records_keeps_bad_entries(tmp_path: Path, raw: str, good_keys: list[str], bad_count: int) -> None:
    got = run_core(tmp_path, f"splitRecords({raw})")
    assert sorted(got["good"]) == good_keys
    assert len(got["bad"]) == bad_count


def test_split_records_does_not_drop_bad_values(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"splitRecords({js({'03L-q01': GOOD, '03L-q02': {'n': '壊れ'}})})")
    assert got == {"good": {"03L-q01": GOOD}, "bad": [{"id": "03L-q02", "value": {"n": "壊れ"}}]}


QUESTIONS = [{"id": f"03L-q0{i}", "chapters": ["s6"]} for i in range(1, 5)] + [TF, {"id": "01L-q02", "chapters": ["s13", "s18"]}]
RECORDS = {"03L-q01": {"n": 1, "ok": 0, "last": False, "at": 1}, "03L-q02": {"n": 1, "ok": 1, "last": True, "at": 1},
           "01L-q01": {"n": 2, "ok": 1, "last": False, "at": 1}, "99L-q01": {"n": 1, "ok": 0, "last": False, "at": 1}}


def test_test_pool_filters(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"""['all', 'wrong', 'unsolved'].map(f => testPool({js(QUESTIONS)}, {{chapters: ['s6', 's18'],
      filter: f}}, {js(RECORDS)})).concat([testPool({js(QUESTIONS)}, {{chapters: ['s13'], filter: 'all'}}, {{}})])""")
    assert got[0] == ["03L-q01", "03L-q02", "03L-q03", "03L-q04", "01L-q01", "01L-q02"]
    assert got[1] == ["03L-q01", "01L-q01"]                # 最後が × の問
    assert got[2] == ["03L-q03", "03L-q04", "01L-q02"]     # 記録の無い問
    assert got[3] == ["01L-q02"]                           # 2 つの章に入る問はどちらの章でも出る


def test_build_test_sizes_and_randomness(tmp_path: Path) -> None:
    pool = [f"03L-q{i:02d}" for i in range(1, 31)]
    got = run_core(tmp_path, f"[buildTest({js(pool)}, 10, {SEEDED}(7)), buildTest({js(pool)}, 20, {SEEDED}(8)),"
                             f" buildTest({js(pool)}, 'all', {SEEDED}(9)), buildTest(['a', 'b'], 10, {SEEDED}(1)),"
                             f" buildTest({js(pool)}, 10, {SEEDED}(7)), buildTest({js(pool)}, 10, {SEEDED}(42))]")
    ten, twenty, everything, small, again, other = got
    assert len(ten) == len(set(ten)) == 10 and set(ten) <= set(pool)
    assert len(twenty) == len(set(twenty)) == 20
    assert sorted(everything) == pool and everything != pool
    assert sorted(small) == ["a", "b"]
    assert again == ten and other != ten


def test_stats_and_chapter_stats(tmp_path: Path) -> None:
    got = run_core(tmp_path, f"[chapterStats({js(RECORDS)}, {js(QUESTIONS)}), stats({{}}, ['x'])]")
    per, empty = got
    assert per["s6"] == {"total": 4, "solved": 2, "lastOk": 1, "wrong": 1, "rate": 50}
    assert per["s18"] == {"total": 2, "solved": 1, "lastOk": 0, "wrong": 1, "rate": 0}
    assert per["s17"] == {"total": 1, "solved": 1, "lastOk": 0, "wrong": 1, "rate": 0}   # ○× の問は両方の章に数える
    assert per["s13"] == {"total": 1, "solved": 0, "lastOk": 0, "wrong": 0, "rate": None}
    assert empty == {"total": 1, "solved": 0, "lastOk": 0, "wrong": 0, "rate": None}


def test_normalize_settings(tmp_path: Path) -> None:
    """やり方（テスト・勉強）と並べ方も保存した設定から読み直す。無い・形の違うやり方はテスト、並べ方はランダムにする"""
    slugs = ["s1", "s6", "s18"]
    got = run_core(tmp_path, f"""[normalizeSettings(null, {js(slugs)}),
      normalizeSettings({{mode: 'study', chapters: ['s6', 'nope'], filter: 'wrong', size: 'all'}}, {js(slugs)}),
      normalizeSettings({{mode: 'Study', chapters: ['nope'], filter: 'x', size: 15}}, {js(slugs)}),
      normalizeSettings({{mode: ['study'], chapters: 's6', filter: 'unsolved', size: 20}}, {js(slugs)}),
      normalizeSettings({{mode: 'test', chapters: ['s18']}}, {js(slugs)}),
      normalizeSettings({{mode: 'study', order: 'source'}}, {js(slugs)}).order,
      normalizeSettings({{mode: 'study', order: 'pdf'}}, {js(slugs)}).order]""")
    assert got[5:] == ["source", "random"]
    got = [{k: v for k, v in g.items() if k != "order"} for g in got[:5]]
    assert got == [{"mode": "test", "chapters": slugs, "filter": "all", "size": 10},
                   {"mode": "study", "chapters": ["s6"], "filter": "wrong", "size": "all"},
                   {"mode": "test", "chapters": slugs, "filter": "all", "size": 10},
                   {"mode": "test", "chapters": slugs, "filter": "unsolved", "size": 20},
                   {"mode": "test", "chapters": ["s18"], "filter": "all", "size": 10}]


def test_build_test_in_order(tmp_path: Path) -> None:
    """資料の順なら並べ替えず先頭から size 問。ランダムなら同じ問の並べ替え"""
    pool = [f"q{i:02d}" for i in range(15)]
    got = run_core(tmp_path, f"[buildTest({js(pool)}, 10, () => 0.5, true), buildTest({js(pool)}, 'all', () => 0.5, true),"
                             f" buildTest({js(pool)}, 'all', () => 0.5, false)]")
    assert got[0] == pool[:10] and got[1] == pool
    assert sorted(got[2]) == pool and got[2] != pool


def test_real_data_questions_in_source_order(real_build: dict) -> None:
    """questions.js の問の並びは資料の文の順（文 ID の順・同じ文なら問 ID の順）。資料の順の出題はこの並びをそのまま使う"""
    qs = real_build["QUESTIONS"]
    keys = [(q["sent"], q["id"]) for q in qs]
    assert len(keys) > 30 and keys == sorted(keys)


def test_is_commit_enter_ignores_ime_composition(tmp_path: Path) -> None:
    got = run_core(tmp_path, """[{key: 'Enter', isComposing: false, keyCode: 13}, {key: 'Enter', isComposing: true, keyCode: 13},
      {key: 'Enter', isComposing: false, keyCode: 229}, {key: 'Process', keyCode: 229}, {key: 'a', keyCode: 65},
      {key: 'Enter'}, null].map(isCommitEnter)""")
    assert got == [True, False, False, False, False, True, False]

"""解く画面の前後の文（今の問の答えだけを伏せる。テストと勉強の両方）と、組の追加の正解の解説を、画面の流れ（DOM の代わり）の上で確かめる。

データは見本の build ではなく、ここで組み立てた questions.js の中身（伏せる語・組の追加の正解を含む 3 問）を使う。
"""

from __future__ import annotations

import json
from pathlib import Path

from conftest import run_screen


def _fill(qid: str, sent: str, before: list[str], blanks: list[dict], **more) -> dict:
    return {"id": qid, "kind": "fill", "chapters": ["s3"], "sent": sent, "before": before, "after": [], "page": 4, "side": "R",
            "unsure": False, "related": None, "blanks": blanks, "groups": [], "extra": [], **more}


def _blank(k: int, answer: str, also: list[str] | None = None, unit: str | None = None) -> dict:
    return {"k": k, "answer": answer, "also": also or [], "unit": unit}


MASK_DATA = {
    "CHAPTERS": [{"slug": "s3", "name": "タンパク質・アミノ酸"}], "CHAPTER_STATUS": {"s3": "complete"},
    "SENTS": {"04R-s01": {"head": "＊見出し", "text": "ソウゴウエイヨウショクは（{{b:04R-q02.1}}）。水分は１０％", "page": 4, "side": "R"},
              "04R-s02": {"head": "＊見出し", "text": "水分が（{{b:04R-q01.1}}）%の（{{b:04R-q01.2}}）", "page": 4, "side": "R"},
              "04R-s03": {"head": None, "text": "3つ答えよう：{{b:04R-q03.1}}・{{b:04R-q03.2}}・{{b:04R-q03.3}}", "page": 4, "side": "R"}},
    "ANSWERS": {"04R-q01.1": "10", "04R-q01.2": "総合栄養食", "04R-q02.1": "保存", "04R-q03.1": "代謝", "04R-q03.2": "免疫",
                "04R-q03.3": "輸送"},
    "QUESTIONS": [
        _fill("04R-q01", "04R-s02", ["04R-s01"], [_blank(1, "10", unit="%"), _blank(2, "総合栄養食", ["そうごうえいようしょく"])]),
        _fill("04R-q02", "04R-s01", [], [_blank(1, "保存")], after=["04R-s02"]),
        _fill("04R-q03", "04R-s03", [], [_blank(1, "代謝"), _blank(2, "免疫"), _blank(3, "輸送")], groups=[[1, 2, 3]],
              extra=[{"group": 1, "answer": "体液浸透圧", "also": []}, {"group": 1, "answer": "酸塩基平衡", "also": []}]),
    ],
}
MASK_FLOW = """
byId('settings-form').ev.submit({ preventDefault() {} });
const t = app.test, scr = () => byId('screen-test'), texts = (root, sel) => root.querySelectorAll(sel).map(p => p.textContent);
const answer = (id, values) => {
  moveTest(t.ids.indexOf(id), false);
  scr().querySelectorAll('input.answer').forEach((inp, k) => type(inp, values[k]));
  return texts(scr(), 'p.is-ctx');
};
const solve = answer('04R-q01', ['10', '総合栄養食']);
const other = answer('04R-q02', ['保存']);
const groupCtx = answer('04R-q03', ['酸塩基平衡', '酸塩基平衡', '筋肉']);
click(buttonOf(scr(), '採点する'));
const item = id => byId(`score-item-${t.ids.indexOf(id)}`);
console.log(JSON.stringify({ solve, other, groupCtx, expl: texts(item('04R-q01'), 'p.is-ctx'),
  note: texts(item('04R-q03'), 'p.group-note'), correct: texts(item('04R-q03'), 'p.correct') }));
"""
STUDY_MASK_FLOW = """
document.querySelectorAll('input[name="mode"]').forEach(r => { r.checked = r.value === 'study'; });
byId('settings-form').ev.submit({ preventDefault() {} });
const s = app.study, scr = () => byId('screen-study'), texts = sel => scr().querySelectorAll(sel).map(p => p.textContent);
const seen = {};
for (let n = 0; n < 5 && !scr().querySelector('h2.score-head'); n++) {
  const id = s.ids[s.index], solve = texts('p.is-ctx');
  click(buttonOf(scr(), '答えを見る'));
  seen[id] = { solve, expl: texts('p.is-ctx'), note: texts('p.group-note'), correct: texts('p.correct') };
  click(buttonOf(scr(), '○ 覚えていた'));
}
console.log(JSON.stringify(seen));
"""


DATA_JS = "".join(f"const {k} = {json.dumps(v, ensure_ascii=False)};\n" for k, v in MASK_DATA.items())


def test_context_hides_the_current_answers_and_group_extra_is_explained(tmp_path: Path) -> None:
    """解く画面の前後の文では、今の問の答え（別表記のカタカナ・全角の数と単位も）を ＿＿＿ で伏せ、ほかの問の答えは
    同じテストに出る問（04R-q02 の「保存」）でも埋めたまま見せる。
    解説では伏せない。組の追加の正解がある問の解説には、候補のうちどれでもよいことを出す"""
    got = run_screen(tmp_path, DATA_JS, MASK_FLOW)
    assert got["solve"] == ["＿＿＿は（保存）。水分は＿＿＿"]   # 「保存」は同じテストの 04R-q02 の答えだが伏せない
    assert got["other"] == ["水分が（10）%の（総合栄養食）"]       # 04R-q02 の画面では、04R-q01 の答えを埋めたまま出す
    assert got["groupCtx"] == []
    assert got["expl"] == ["ソウゴウエイヨウショクは（保存）。水分は１０％"]
    assert got["note"] == ["①②③ は順不同。次の 5 つのうち、どの 3 つを書いても正解: 代謝・免疫・輸送・体液浸透圧・酸塩基平衡"]
    assert got["correct"] == ["正解: 上の候補のうち、ほかの欄に書いていないもの"] * 2   # 2 回目の酸塩基平衡と「筋肉」


def test_study_context_hides_only_the_current_answers(tmp_path: Path) -> None:
    """勉強でも、答えを見る前の前後の文はテストの解く画面と同じ（今の問の答えだけ伏せる）。答えを見た後は伏せずに出し、
    組の追加の正解の説明と、欄ごとの正解も出す"""
    got = run_screen(tmp_path, DATA_JS, STUDY_MASK_FLOW)
    assert sorted(got) == ["04R-q01", "04R-q02", "04R-q03"]
    assert got["04R-q01"]["solve"] == ["＿＿＿は（保存）。水分は＿＿＿"]
    assert got["04R-q01"]["expl"] == ["ソウゴウエイヨウショクは（保存）。水分は１０％"]
    assert got["04R-q01"]["correct"] == ["① 正解: 10（%）", "② 正解: 総合栄養食（別の書き方: そうごうえいようしょく）"]
    assert got["04R-q02"]["solve"] == got["04R-q02"]["expl"] == ["水分が（10）%の（総合栄養食）"]
    assert got["04R-q03"]["note"] == ["①②③ は順不同。次の 5 つのうち、どの 3 つを書いても正解: 代謝・免疫・輸送・体液浸透圧・酸塩基平衡"]
    assert got["04R-q03"]["correct"] == ["① 正解: 代謝", "② 正解: 免疫", "③ 正解: 輸送"]

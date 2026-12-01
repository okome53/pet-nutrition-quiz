"""解く画面の前後の文（同じテストの問の答えを伏せる）と、組の追加の正解の解説を、画面の流れ（DOM の代わり）の上で確かめる。

データは見本の build ではなく、ここで組み立てた questions.js の中身（伏せる語・組の追加の正解を含む 2 問）を使う。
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
const groupCtx = answer('04R-q03', ['酸塩基平衡', '酸塩基平衡', '筋肉']);
click(buttonOf(scr(), '採点する'));
const item = id => byId(`score-item-${t.ids.indexOf(id)}`);
console.log(JSON.stringify({ solve, groupCtx, expl: texts(item('04R-q01'), 'p.is-ctx'),
  note: texts(item('04R-q03'), 'p.group-note'), correct: texts(item('04R-q03'), 'p.correct') }));
"""


def test_context_hides_the_current_answers_and_group_extra_is_explained(tmp_path: Path) -> None:
    """解く画面の前後の文では、今の問の答え（別表記のカタカナ・全角の数と単位も）を ＿＿＿ で伏せ、テストに入っていない問の答えは埋める。
    解説では伏せない。組の追加の正解がある問の解説には、候補のうちどれでもよいことを出す"""
    data_js = "".join(f"const {k} = {json.dumps(v, ensure_ascii=False)};\n" for k, v in MASK_DATA.items())
    got = run_screen(tmp_path, data_js, MASK_FLOW)
    assert got["solve"] == ["＿＿＿は（保存）。水分は＿＿＿"]
    assert got["groupCtx"] == []
    assert got["expl"] == ["ソウゴウエイヨウショクは（保存）。水分は１０％"]
    assert got["note"] == ["①②③ は順不同。次の 5 つのうち、どの 3 つを書いても正解: 代謝・免疫・輸送・体液浸透圧・酸塩基平衡"]
    assert got["correct"] == ["正解: 上の候補のうち、ほかの欄に書いていないもの"] * 2   # 2 回目の酸塩基平衡と「筋肉」

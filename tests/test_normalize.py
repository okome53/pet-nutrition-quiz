"""判定の正規化（normalize）と丸数字を、Python（scripts/common.py）と JS（docs/core.js）の両方に同じ表で通す。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from common import accepted_forms, circled, normalize, parse_pages, where_label
from conftest import DOCS, run_js

# （入力, そろえた形）。data/SCHEMA.md の「判定」の順のとおりになること
TABLE = [
    ("総合栄養食", "総合栄養食"),
    (" 総合 栄養食　", "総合栄養食"),                 # 空白（全角を含む）を除く
    ("１０", "10"),                                   # 全角数字
    ("ＡＤＥＫ", "adek"),                             # 全角英字 → 半角・小文字
    ("タンパク質", "たんぱく質"),                     # カタカナ → ひらがな
    ("ﾀﾝﾊﾟｸ質", "たんぱく質"),                        # 半角カナ
    ("ヴィタミン", "ゔぃたみん"),
    ("25〜35", "25〜35"),
    ("25-35", "25〜35"),                              # 数字に挟まれた範囲の印
    ("25～35", "25〜35"),
    ("25~35", "25〜35"),
    ("6ー7", "6〜7"),                                 # iPhone のかな入力の「ー」
    ("6−7", "6〜7"),
    ("1-2-3", "1〜2〜3"),
    ("ビタミン-E", "びたみん-e"),                     # 数字に挟まれていない - はそのまま
    ("1,000", "1000"),                                # 3 桁区切り
    ("1,000,000kcal", "1000000kcal"),
    ("1,2", "1,2"),                                   # 3 桁区切りでないカンマは残す
    ("6ヶ月", "6か月"),
    ("6ヵ月", "6か月"),
    ("6ケ月", "6か月"),
    ("6カ月", "6か月"),
    ("（品質）", "(品質)"),                           # 括弧の種類
    ("【品質】", "(品質)"),
    ("「品質」", "(品質)"),
    ("おいしく。", "おいしく"),                       # 末尾の句点
    ("おいしく．", "おいしく"),
    ("1.6", "1.6"),
    ("A.D.E.K", "a.d.e.k"),
    ("", ""),
    ("　", ""),
]


@pytest.mark.parametrize(("text", "expected"), TABLE)
def test_python_normalize(text: str, expected: str) -> None:
    assert normalize(text) == expected


def test_js_normalize_and_circled_match_python(tmp_path: Path) -> None:
    texts = [t for t, _ in TABLE]
    ns = [None, 1, 3, 20, 21, 35, 36, 50, 51]
    out = run_js(tmp_path, [(DOCS / "core.js").read_text(encoding="utf-8"),
                            f"console.log(JSON.stringify([{json.dumps(texts, ensure_ascii=False)}.map(normalize),"
                            f" {json.dumps(ns)}.map(circled), [whereLabel(7, 'L'), whereLabel(12, 'R')]]));"])
    got = json.loads(out)
    assert got[0] == [e for _, e in TABLE]
    assert got[1] == [circled(n) for n in ns]
    assert got[2] == [where_label(7, "L"), where_label(12, "R")] == ["PDF 7 ページ（左）", "PDF 12 ページ（右）"]


def test_accepted_forms_match_js(tmp_path: Path) -> None:
    blanks = [{"answer": "10", "also": [], "unit": "%"},
              {"answer": "炭水化物", "also": ["たんすいかぶつ"], "unit": None},
              {"answer": "63", "also": ["約63"], "unit": "日"}]
    out = run_js(tmp_path, [(DOCS / "core.js").read_text(encoding="utf-8"),
                            f"console.log(JSON.stringify({json.dumps(blanks, ensure_ascii=False)}.map(acceptedOf)));"])
    assert [set(x) for x in json.loads(out)] == [accepted_forms(b) for b in blanks]
    assert accepted_forms(blanks[0]) == {"10", "10%"}


@pytest.mark.parametrize(("text", "pages"), [("3", [3]), ("1-6", [1, 2, 3, 4, 5, 6]), ("34,1", [1, 34])])
def test_parse_pages(text: str, pages: list[int]) -> None:
    assert parse_pages(text) == pages


@pytest.mark.parametrize("text", ["0", "35", "5-3", "a", "3,,4"])
def test_parse_pages_rejects(text: str) -> None:
    with pytest.raises(ValueError):
        parse_pages(text)

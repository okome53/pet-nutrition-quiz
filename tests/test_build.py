"""scripts/build.py の確かめ。見本（tests/fixtures/）を写して壊し、検査に落ちたら何も書き出さないことなどを見る。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

import build
from conftest import REPO_ROOT, build_args, fixture_page_map, read_questions_js


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def edit_page(paths: dict, nn: str, change: Callable[[dict], None]) -> None:
    path = paths["pages"] / f"{nn}.json"
    data = load(path)
    change(data)
    save(path, data)


def half3(d: dict) -> dict:
    return d["halves"]["L"]


def q3(d: dict, qid: str) -> dict:
    return next(q for q in half3(d)["questions"] if q["id"] == qid)


def s3(d: dict, sid: str) -> dict:
    return next(s for s in half3(d)["sents"] if s["id"] == sid)


# ---------------------------------------------------------------- 見本がそのまま通ること


def test_sample_builds(sample_build: dict) -> None:
    assert sample_build["code"] == 0
    data = sample_build["data"]
    assert set(data) == {"CHAPTERS", "SENTS", "ANSWERS", "QUESTIONS"}


def test_only_complete_chapters_are_output(sample_build: dict) -> None:
    """s1 は 04R を転記していないので出ない。○× の問は内容の章と s18 の両方に入る"""
    data = sample_build["data"]
    assert [c["slug"] for c in data["CHAPTERS"]] == ["s6", "s13", "s17", "s18"]
    chapters = {q["id"]: q["chapters"] for q in data["QUESTIONS"]}
    assert "03L-q03" not in chapters
    assert chapters["01L-q01"] == ["s17", "s18"] and chapters["01L-q03"] == ["s13", "s18"]
    assert chapters["03L-q01"] == ["s6"]


def test_question_shape_and_explanation_sentences(sample_build: dict) -> None:
    data = sample_build["data"]
    q = next(q for q in data["QUESTIONS"] if q["id"] == "03L-q02")
    assert q == {"id": "03L-q02", "kind": "fill", "chapters": ["s6"], "sent": "03L-s03", "prev": "03L-s02",
                 "next": "03L-s04", "page": 3, "side": "L", "unsure": False, "related": None,
                 "blanks": [{"k": 1, "answer": "保存", "also": [], "unit": None}], "groups": []}
    q4 = next(q for q in data["QUESTIONS"] if q["id"] == "03L-q04")
    assert q4["unsure"] is True and q4["prev"] is None   # 見出しの違う前の文は出さない
    tf = next(q for q in data["QUESTIONS"] if q["id"] == "01L-q01")
    assert tf["related"] == {"sent": "03L-s05", "via": "タンパク質"}
    # 関連文の空欄（s1 の問で、出さない章のもの）も答えで埋められる
    assert "03L-s05" in data["SENTS"] and data["ANSWERS"]["03L-q03.2"] == "タンパク質"
    assert data["SENTS"]["03L-s03"] == {"head": "＊ドライフード", "text": "利点：比較的安価で、（{{b:03L-q02.1}}）がきく。",
                                        "page": 3, "side": "L"}


def test_all_flag_outputs_incomplete_chapters(sample, capsys) -> None:
    assert build.main(build_args(sample, "--all")) == 0
    data = read_questions_js(sample["js"])
    assert [c["slug"] for c in data["CHAPTERS"]] == ["s1", "s6", "s13", "s17", "s18"]
    assert "コミットしない" in capsys.readouterr().err


def test_missing_related_row_withholds_the_chapter(sample, capsys) -> None:
    rel = load(sample["related"] / "s6.json")
    del rel["03L-q06"]
    save(sample["related"] / "s6.json", rel)
    assert build.main(build_args(sample, "--partial")) == 0
    data = read_questions_js(sample["js"])
    assert "s6" not in [c["slug"] for c in data["CHAPTERS"]]
    assert "関連文の行が無い問 1（03L-q06）" in capsys.readouterr().out


def test_empty_data_writes_empty_questions(tmp_path: Path) -> None:
    pm = tmp_path / "page_map.json"
    save(pm, fixture_page_map())
    out = tmp_path / "questions.js"
    code = build.main(["--partial", "--src", str(tmp_path / "none"), "--related", str(tmp_path / "none2"), "--page-map", str(pm),
                       "--doubled-allow", str(tmp_path / "no.json"), "--out-js", str(out), "--review", str(tmp_path / "r.md")])
    assert code == 0
    assert read_questions_js(out) == {"CHAPTERS": [], "SENTS": {}, "ANSWERS": {}, "QUESTIONS": []}


def test_strict_mode_requires_all_pages(sample, capsys) -> None:
    assert build.main(build_args(sample)) == 1
    assert "ページがない" in capsys.readouterr().err
    assert not sample["js"].exists()


def test_pages_option_limits_what_is_read(sample) -> None:
    assert build.main(build_args(sample, "--partial", "--pages", "3")) == 0
    data = read_questions_js(sample["js"])
    assert {q["id"][:3] for q in data["QUESTIONS"]} == {"03L"}


def test_vanished_ids_are_warned(sample, capsys) -> None:
    sample["js"].parent.mkdir(parents=True)
    sample["js"].write_text('const QUESTIONS = [{"id":"03L-q09"},{"id":"03L-q01"}];\n', encoding="utf-8")
    assert build.main(build_args(sample, "--partial")) == 0
    err = capsys.readouterr().err
    assert "03L-q09 が無くなった" in err and "03L-q01 が無くなった" not in err


def test_js_escapes_script_breakers() -> None:
    js = build.to_js({"X": {"t": "</script><!--   "}})
    assert "<" not in js and " " not in js and " " not in js
    assert json.loads(js.removeprefix("const X = ").rstrip(";\n")) == {"t": "</script><!--   "}


# ---------------------------------------------------------------- 崩れた例では何も書き出さない


BREAKS: list[tuple[str, str, Callable[[dict], None], str]] = [
    ("03", "印と空欄の数が合わない", lambda d: s3(d, "03L-s03").update(text="利点：比較的安価で、（　）がきく。"), "印"),
    ("03", "kind が違う", lambda d: q3(d, "03L-q06").update(kind="mcq"), "kind は fill・choice・tf"),
    ("03", "文を 2 つの問が指す", lambda d: half3(d)["questions"].append(
        {"kind": "tf", "id": "03L-q07", "sent": "03L-s08", "answer": True, "unsure": None}), "2 つの問が指している"),
    ("03", "カタカナの別表記を登録", lambda d: q3(d, "03L-q03")["blanks"][1].update(also=["たんぱく質"]), "登録不要"),
    ("03", "単位が空欄の後に無い", lambda d: q3(d, "03L-q02")["blanks"][0].update(unit="g"), "unit「g」"),
    ("03", "赤字に無い語を赤字の空欄に", lambda d: q3(d, "03L-q04")["blanks"][0].update(src="red"), "red に無い"),
    ("03", "答えに単位を重ねる", lambda d: q3(d, "03L-q01")["blanks"][0].update(answer="10%", unit=None), "すぐ後"),
    ("03", "ID の頭が半面と違う", lambda d: q3(d, "03L-q06").update(id="04L-q06"), "03L-q01 の形"),
    ("03", "page_map に無い章", lambda d: s3(d, "03L-s02").update(chapter="s9"), "others に足す"),
    ("03", "答えが空", lambda d: q3(d, "03L-q02")["blanks"][0].update(answer=" "), "answer が空"),
    ("03", "選択の正解が無い記号", lambda d: q3(d, "03L-q06").update(answer="C"), "選択肢の記号"),
    ("03", "白紙の半面を入れた", lambda d: d["halves"].update(R=d["halves"]["L"]), "白紙でない半面"),
    ("01", "○× の答えが文字", lambda d: d["halves"]["L"]["questions"][0].update(answer="×"), "true か false"),
    ("01", "○× の文に空欄の印", lambda d: d["halves"]["L"]["sents"][1].update(text="1. {{b:01L-q01.1}}"), "印"),
]


@pytest.mark.parametrize(("nn", "label", "change", "message"), BREAKS, ids=[b[1] for b in BREAKS])
def test_broken_page_writes_nothing(sample, capsys, nn: str, label: str, change, message: str) -> None:
    sample["js"].parent.mkdir(parents=True)
    sample["js"].write_text("前回の中身", encoding="utf-8")
    edit_page(sample, nn, change)
    assert build.main(build_args(sample, "--partial")) == 1
    err = capsys.readouterr().err
    assert message in err and "何も書き出していない" in err
    assert sample["js"].read_text(encoding="utf-8") == "前回の中身"
    assert not sample["review"].exists()


@pytest.mark.parametrize(("slug", "row", "message"), [
    ("s17", {"01L-q01": {"sent": "01L-s04", "via": "タンパク質"}}, "同じ PDF ページ"),
    ("s17", {"01L-q01": {"sent": "01L-s02", "via": "タンパク質"}}, "問の文・前後の文"),
    ("s17", {"01L-q01": {"sent": "03L-s05", "via": "脂質"}}, "問の文 01L-s02 に入っていない"),
    ("s17", {"01L-q01": {"sent": "03L-s05", "via": "質"}}, "2 文字以上"),
    ("s17", {"01L-q01": {"sent": "12R-s01", "via": "タンパク質"}}, "そのページがまだ転記されていない"),
    ("s6", {"01L-q01": None}, "related/s17.json に書く"),
    ("s6", {"03L-q77": None}, "そういう問が無い"),
])
def test_broken_related_writes_nothing(sample, capsys, slug: str, row: dict, message: str) -> None:
    rel = load(sample["related"] / f"{slug}.json")
    rel.update(row)
    save(sample["related"] / f"{slug}.json", rel)
    assert build.main(build_args(sample, "--partial")) == 1
    assert message in capsys.readouterr().err
    assert not sample["js"].exists()


def test_doubled_allow_rows_must_still_be_needed(sample, capsys) -> None:
    save(sample["allow"], {"03L-q02.1": "重なりが無いのに残した行"})
    assert build.main(build_args(sample, "--partial")) == 1
    assert "今は重なりが無い" in capsys.readouterr().err


# ---------------------------------------------------------------- review.md


def test_review_lists_everything_in_chapter_order(sample_build: dict) -> None:
    review = sample_build["review"]
    for needle in ("`03L-q04` ①「定量」", "理由: 「定量」か「定時」", "`03L-q04` ②（赤字）「1〜2」", "`03L-q05` ①（手書き）「自由採食」",
                   "「30×5+70=220」", "「多く」", "`03L-s09`", "`01L-q01`（PDF 1 ページ（左）・腎疾患・肝疾患） → `03L-s05`",
                   "via「タンパク質」", "`03L-q03`（PDF 3 ページ（左）・栄養と栄養素） → 関連文なし", "`01L-q03`「○」"):
        assert needle in review, needle
    assert all(line.startswith("- [ ] ") for line in review.splitlines() if line.startswith("- [") )
    related = review.split("## 関連文")[1]
    order = [related.index(x) for x in ("`03L-q03`", "`03L-q01`", "`01L-q03`", "`01L-q01`")]
    assert order == sorted(order)   # 章の順（s1 → s6 → s13 → s17）


def test_real_page_map_is_valid() -> None:
    """data/page_map.json は 34 ページ分そろい、形が合う"""
    from validate import check_page_map
    raw = load(REPO_ROOT / "data" / "page_map.json")
    assert check_page_map(raw) == []
    assert len(raw) == 68 and sum(v["layout"] == "blank" for v in raw.values()) == 14


def test_real_data_builds_partially(tmp_path: Path) -> None:
    """data/pages と data/related の今の中身が検査を通る（書き出しは一時フォルダへ）"""
    code = build.main(["--partial", "--out-js", str(tmp_path / "q.js"), "--review", str(tmp_path / "r.md")])
    assert code == 0

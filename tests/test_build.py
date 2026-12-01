"""scripts/build.py の確かめ。見本（tests/fixtures/）を写して壊し、検査に落ちたら何も書き出さないことなどを見る。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

import pytest

import build
import context
from conftest import BLANK, REPO_ROOT, build_args, fixture_page_map, read_questions_js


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
    assert set(data) == {"CHAPTERS", "CHAPTER_STATUS", "SENTS", "ANSWERS", "QUESTIONS"}


def test_questions_of_partial_chapters_are_output(sample_build: dict) -> None:
    """関連文の行がある問はすべて出る。s1 は 04R を転記していない（転記中）が、03L にある s1 の問は出る。
    ○× の問は内容の章と s18 の両方に入る"""
    data = sample_build["data"]
    assert [c["slug"] for c in data["CHAPTERS"]] == ["s1", "s6", "s13", "s17", "s18"]
    assert data["CHAPTER_STATUS"] == {"s1": "partial", "s6": "complete", "s13": "complete", "s17": "complete",
                                      "s18": "complete"}
    chapters = {q["id"]: q["chapters"] for q in data["QUESTIONS"]}
    assert len(chapters) == 9 and chapters["03L-q03"] == ["s1"]
    assert chapters["01L-q01"] == ["s17", "s18"] and chapters["01L-q03"] == ["s13", "s18"]
    assert chapters["03L-q01"] == ["s6"]


def test_partial_chapters_are_reported(sample, capsys) -> None:
    assert build.main(build_args(sample, "--partial")) == 0
    out = capsys.readouterr().out
    assert "転記中の章: s1 栄養と栄養素 — 転記していない半面 1（04R）" in out
    assert "章 5・うち転記中 1" in out and "出さない問" not in out
    assert "前後の文を 7 文で切った問: なし" in out


def test_long_context_is_cut_and_reported(sample, capsys) -> None:
    """同じ見出しの文が 9 つあると、括弧の問の前後の文は近い順に 7 文で切り、切った問を標準出力に出す"""
    edit_page(sample, "03", lambda d: [s.update(head="＊ドライフード") for s in half3(d)["sents"]])
    assert build.main(build_args(sample, "--partial")) == 0
    assert "前後の文を 7 文で切った問: 5（03L-q01・03L-q02・03L-q03・03L-q04・03L-q05）" in capsys.readouterr().out
    q = next(q for q in read_questions_js(sample["js"])["QUESTIONS"] if q["id"] == "03L-q01")
    assert (q["before"], q["after"]) == (["03L-s01"], [f"03L-s0{i}" for i in range(3, 9)])


@pytest.mark.parametrize(("half", "entry", "status"), [
    # 転記していない半面の others にある章も転記中
    ("04R", {"doc": "B", "page": None, "layout": "print", "chapter": "s1", "others": ["s6"]},
     {"s1": "partial", "s6": "partial"}),
    # 白紙の半面は数えない（04R を白紙にすると、s1 に属しうる半面は 03L だけになる）
    ("04R", dict(BLANK), {"s1": "complete", "s6": "complete"}),
])
def test_chapter_status_follows_page_map(sample, half: str, entry: dict, status: dict) -> None:
    page_map = load(sample["page_map"])
    page_map[half] = entry
    save(sample["page_map"], page_map)
    assert build.main(build_args(sample, "--partial")) == 0
    got = read_questions_js(sample["js"])["CHAPTER_STATUS"]
    assert {c: got[c] for c in status} == status and got["s18"] == "complete"


def test_question_shape_and_explanation_sentences(sample_build: dict) -> None:
    data = sample_build["data"]
    q = next(q for q in data["QUESTIONS"] if q["id"] == "03L-q02")
    assert q == {"id": "03L-q02", "kind": "fill", "chapters": ["s6"], "sent": "03L-s03", "before": ["03L-s02"],
                 "after": ["03L-s04"], "page": 3, "side": "L", "unsure": False, "related": None,
                 "blanks": [{"k": 1, "answer": "保存", "also": [], "unit": None}], "groups": [], "extra": []}
    q4 = next(q for q in data["QUESTIONS"] if q["id"] == "03L-q04")
    assert q4["unsure"] is True and q4["before"] == [] and q4["after"] == ["03L-s07"]   # 見出しの違う前の文は出さない
    tf = next(q for q in data["QUESTIONS"] if q["id"] == "01L-q01")
    assert tf["related"] == {"sent": "03L-s05", "via": "タンパク質"}
    # 関連文の空欄も答えで埋められる
    assert "03L-s05" in data["SENTS"] and data["ANSWERS"]["03L-q03.2"] == "タンパク質"
    assert data["SENTS"]["03L-s03"] == {"head": "＊ドライフード", "text": "利点：比較的安価で、（{{b:03L-q02.1}}）がきく。",
                                        "page": 3, "side": "L"}


# ---------------------------------------------------------------- 前後の文


def test_context_follows_the_kind(sample_build: dict) -> None:
    """括弧の問は同じ見出しの文を全部（資料の順に前と後ろへ）。○× と選択問題は解説用のすぐ前とすぐ後だけ。
    前後の文と、その中のほかの問の空欄の答えもデータに入る"""
    data = sample_build["data"]
    by_id = {q["id"]: q for q in data["QUESTIONS"]}
    assert (by_id["03L-q01"]["before"], by_id["03L-q01"]["after"]) == ([], ["03L-s03", "03L-s04"])
    assert (by_id["01L-q01"]["before"], by_id["01L-q01"]["after"]) == ([], ["01L-s03"])
    assert (by_id["03L-q06"]["before"], by_id["03L-q06"]["after"]) == ([], ["03L-s09"])
    for q in data["QUESTIONS"]:
        for sid in q["before"] + q["after"]:
            assert data["SENTS"][sid]["head"] == data["SENTS"][q["sent"]]["head"]
    refs = {ref for s in data["SENTS"].values() for ref in re.findall(r"\{\{b:([^{}]*)\}\}", s["text"])}
    assert refs and refs <= set(data["ANSWERS"])


def sents_of(*rows: tuple) -> list[dict]:
    """(head, text) か (head, text, chapter) の並びを文にする"""
    return [{"id": f"03L-s{i:02d}", "head": r[0], "text": r[1], **({"chapter": r[2]} if len(r) > 2 else {})}
            for i, r in enumerate(rows, 1)]


@pytest.mark.parametrize(("rows", "i", "want"), [
    # 同じ head の文は続いていなくても入る。見出しと同じ語の文（見出しそのもの）は入れない
    ([("＊ビタミン", "＊ビタミン"), ("・脂溶性", "A、D"), ("＊ビタミン", "脂溶性は…"), ("・水溶性", "B、C"),
      ("＊ビタミン", "水溶性は…")], 2, [2, 4]),
    # head が null: 続く null の文で章が同じもの。章が変わる所と、次の節の見出しの文（「雄の精巣について。」）で切る
    ([(None, "表題"), (None, "計算 1"), (None, "計算 2"), (None, "係数の表"), ("＊次", "別の節"), (None, "計算 3")], 1, [0, 1, 2, 3]),
    ([("＊組", "a"), (None, "3つ答えよう"), (None, "雄の精巣について。", "s10"), ("＊雄の精巣について。", "b", "s10")], 1, [1]),
    ([(None, "3つ答えよう"), (None, "雄の精巣について。"), ("＊雄の精巣について。", "b")], 0, [0]),
    # 見出しの文が無く、章だけが変わる所でも切る
    ([(None, "3つ答えよう"), (None, "別の章の問", "s10"), ("＊次", "c")], 0, [0]),
])
def test_context_unit(rows: list, i: int, want: list[int]) -> None:
    assert context.unit(sents_of(*rows), i, "s6") == want


def test_context_keeps_the_nearest_sentences() -> None:
    """長いまとまりは、問の文に近い順に MAX_CONTEXT 文まで（資料の順に前と後ろへ分ける）"""
    members = list(range(12))
    before, after = context.nearest(members, 2)
    assert context.MAX_CONTEXT == 7
    assert (before, after) == ([0, 1], [3, 4, 5, 6, 7])
    assert context.nearest(members, 6) == ([2, 3, 4, 5], [7, 8, 9])   # 同じ近さなら資料の前の方
    assert context.nearest([4, 9], 9) == ([4], [])


def test_real_data_context(real_build: dict) -> None:
    """実データ: 括弧の問の前後の文は同じ半面の同じまとまり（head が同じ・head が null なら null）。
    ○× と選択問題はすぐ前とすぐ後の 1 文ずつまで"""
    data = real_build
    for q in data["QUESTIONS"]:
        own = data["SENTS"][q["sent"]]
        for sid in q["before"] + q["after"]:
            s = data["SENTS"][sid]
            assert (s["head"], s["page"], s["side"]) == (own["head"], own["page"], own["side"]), (q["id"], sid)
        if q["kind"] != "fill":
            assert len(q["before"]) <= 1 and len(q["after"]) <= 1
    by_id = {q["id"]: q for q in data["QUESTIONS"]}
    assert by_id["05L-q01"]["after"] == ["05L-s03", "05L-s04", "05L-s05", "05L-s06"]   # 見出しの無い計算と係数の表
    assert by_id["04R-q03"]["before"] == by_id["04R-q03"]["after"] == []              # 次の節（雄の精巣）は入れない
    assert by_id["06R-q02"]["after"] == ["06R-s06"] and by_id["06R-q09"]["after"] == []


def drop_rows(paths: dict, slug: str, *qids: str) -> None:
    rel = load(paths["related"] / f"{slug}.json")
    for qid in qids:
        del rel[qid]
    save(paths["related"] / f"{slug}.json", rel)


def test_question_without_related_row_is_withheld(sample, capsys) -> None:
    """関連文の行が無い問だけを出さない（同じ章のほかの問は出る）。review.md には「まだ行が無い」で出る"""
    drop_rows(sample, "s6", "03L-q06")
    assert build.main(build_args(sample, "--partial")) == 0
    data = read_questions_js(sample["js"])
    ids = {q["id"] for q in data["QUESTIONS"]}
    assert "03L-q06" not in ids and "03L-q01" in ids
    assert "s6" in [c["slug"] for c in data["CHAPTERS"]] and data["CHAPTER_STATUS"]["s6"] == "complete"
    assert "出さない問: s6 フードの種類・与え方・添加物 — 関連文の行が無い問 1（03L-q06）" in capsys.readouterr().out
    assert "`03L-q06`（PDF 3 ページ（左）・フードの種類・与え方・添加物） → まだ行が無い" in sample["review"].read_text(encoding="utf-8")


def test_chapter_with_no_rows_is_not_listed(sample) -> None:
    """問が 0 の章（s1 の行を消すと s1 の問が出ない）はトップに出さない"""
    drop_rows(sample, "s1", "03L-q03")
    assert build.main(build_args(sample, "--partial")) == 0
    data = read_questions_js(sample["js"])
    assert "s1" not in [c["slug"] for c in data["CHAPTERS"]] and "s1" not in data["CHAPTER_STATUS"]


def test_all_flag_also_outputs_questions_without_rows(sample, capsys) -> None:
    drop_rows(sample, "s6", "03L-q06")
    assert build.main(build_args(sample, "--all")) == 0
    data = read_questions_js(sample["js"])
    q = next(q for q in data["QUESTIONS"] if q["id"] == "03L-q06")
    assert q["related"] is None
    captured = capsys.readouterr()
    assert "--all で出した問: s6" in captured.out and "コミットしない" in captured.err


def test_empty_data_writes_empty_questions(tmp_path: Path) -> None:
    pm = tmp_path / "page_map.json"
    save(pm, fixture_page_map())
    out = tmp_path / "questions.js"
    code = build.main(["--partial", "--src", str(tmp_path / "none"), "--related", str(tmp_path / "none2"), "--page-map", str(pm),
                       "--doubled-allow", str(tmp_path / "no.json"), "--out-js", str(out), "--review", str(tmp_path / "r.md")])
    assert code == 0
    assert read_questions_js(out) == {"CHAPTERS": [], "CHAPTER_STATUS": {}, "SENTS": {}, "ANSWERS": {}, "QUESTIONS": []}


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


def hand_list(d: dict, head: str | None) -> None:
    """03L-s07（手書きの文）を、印刷の語の横に書いた手書きの列挙（空欄 4 つ・全部 1 つの順不同の組）にする"""
    s3(d, "03L-s07").update(head=head, text="、".join(f"{{{{b:03L-q05.{k}}}}}" for k in range(1, 5)))
    q3(d, "03L-q05").update(groups=[[1, 2, 3, 4]], blanks=[
        {"k": k, "answer": a, "also": [], "unit": None, "src": "hand", "unsure": None} for k, a in enumerate("ADEK", 1)])


def extra(answer: str, group=1, also=None, unsure=None) -> dict:
    """順不同の組の追加の正解 1 つ"""
    return {"group": group, "answer": answer, "also": also or [], "src": "hand", "unsure": unsure}


UNCOVERED = "は手書き・赤字なのに、問にも hand_skipped にもなっていない"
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
    # 手書き・赤字を含む文が、問にも hand_skipped（near）にもなっていない
    ("03", "手書きの文を問にも hand_skipped にもしない", lambda d: s3(d, "03L-s04").update(src="hand"), f"03L-s04 {UNCOVERED}"),
    ("03", "赤字の文を問にも hand_skipped にもしない", lambda d: s3(d, "03L-s04").update(ink="red"), f"03L-s04 {UNCOVERED}"),
    ("03", "赤字の語を含む文を問にも hand_skipped にもしない", lambda d: s3(d, "03L-s04").update(red=["嗜好性"]),
     f"03L-s04 {UNCOVERED}"),
    # 手書きの列挙の例外（1 文 3 つまでを超えてよい）は head が無ければ効かない
    ("03", "手書きの列挙に head が無い", lambda d: hand_list(d, None), "1 文 3 つまで"),
    # 組の追加の正解（extra）: 組の番号・組の中の候補の重なり・形
    ("03", "追加の正解の組の番号が無い", lambda d: q3(d, "03L-q03").update(extra=[extra("ビタミン", group=2)]),
     "group は順不同の組の番号"),
    ("03", "組の無い問に追加の正解", lambda d: q3(d, "03L-q02").update(extra=[extra("ビタミン")]), "この問の組は 0 つ"),
    ("03", "追加の正解が欄の答えと同じ形", lambda d: q3(d, "03L-q03").update(extra=[extra("たんぱく質")]),
     "組 1 の追加の正解「たんぱく質」と空欄 2 は同じ形「たんぱく質」"),
    ("03", "追加の正解どうしが同じ形", lambda d: q3(d, "03L-q03").update(extra=[extra("ビタミン"), extra("びたみん")]),
     "同じ語が 2 つの欄で ○ になる"),
    ("03", "追加の正解が空の配列", lambda d: q3(d, "03L-q03").update(extra=[]), "キーごと消す"),
    ("03", "選択問題に追加の正解", lambda d: q3(d, "03L-q06").update(extra=[extra("ビタミン")]), "余分 ['extra']"),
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


@pytest.mark.parametrize("change", [
    lambda d: hand_list(d, "＊フードの与え方"),
    lambda d: (s3(d, "03L-s04").update(src="hand"),
               half3(d)["hand_skipped"].append({"near": "03L-s04", "text": "メモ", "why": "問にしない書き込み"})),
], ids=["hand-list-with-head", "hand-sent-in-hand-skipped"])
def test_allowed_hand_writing_builds(sample, change) -> None:
    """head のある手書きの列挙は空欄 4 つでも通る。手書きの文は hand_skipped の near で指せば問にしなくてよい"""
    edit_page(sample, "03", change)
    assert build.main(build_args(sample, "--partial")) == 0


def test_group_extra_is_output_and_listed(sample) -> None:
    """組の追加の正解は questions.js（group・answer・also）と review.md（一覧・要確認）に出る"""
    edit_page(sample, "03", lambda d: q3(d, "03L-q03").update(
        extra=[extra("ビタミン"), extra("無機質", also=["むきしつ"], unsure="「無」か「舞」")]))
    assert build.main(build_args(sample, "--partial")) == 0
    q = next(q for q in read_questions_js(sample["js"])["QUESTIONS"] if q["id"] == "03L-q03")
    assert q["extra"] == [{"group": 1, "answer": "ビタミン", "also": []}, {"group": 1, "answer": "無機質", "also": ["むきしつ"]}]
    assert q["unsure"] is True   # 追加の正解の要確認も、問の「要確認」の札になる
    review = sample["review"].read_text(encoding="utf-8")
    assert "- [ ] `03L-q03` ①②③ の追加の正解（手書き）「ビタミン」（PDF 3 ページ（左）・栄養と栄養素）" in review
    assert "理由: 「無」か「舞」" in review and "組の追加の正解 2" in review


@pytest.mark.parametrize(("slug", "row", "message"), [
    ("s17", {"01L-q01": {"sent": "01L-s04", "via": "タンパク質"}}, "同じ PDF ページ"),
    ("s17", {"01L-q01": {"sent": "01L-s02", "via": "タンパク質"}}, "問の文・前後の文"),
    ("s6", {"03L-q01": {"sent": "03L-s03", "via": "ドライ"}}, "関連文 03L-s03 は問の文・前後の文"),   # 括弧の問の前後の文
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
    # 04R-q03 の追加の正解「酸塩基平衡」の読みの迷いは、review.md の「要確認」に出る
    unsure = (tmp_path / "r.md").read_text(encoding="utf-8").split("## 要確認")[1].split("\n## ")[0]
    assert "`04R-q03` ①②③ の追加の正解（手書き）「酸塩基平衡」" in unsure and "「差」にも見える" in unsure

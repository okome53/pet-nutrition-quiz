"""scripts/diff_verify.py（盲読と転記の突き合わせ）の確かめ。転記は見本（tests/fixtures/pages/01.json・03.json）を使う。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import diff_verify
from conftest import FIXTURES

PAGES = {nn: json.loads((FIXTURES / "pages" / f"{nn:02d}.json").read_text(encoding="utf-8")) for nn in (1, 3)}


def canonical_blind(page: dict) -> list[dict]:
    """転記から、決まりの形（SCHEMA.md の 10.）の盲読を作る。読む順・1 つの答えに 1 記録"""
    out = []
    for side, half in page["halves"].items():
        by_sent = {q["sent"]: q for q in half["questions"]}
        for s in half["sents"]:
            q = by_sent.get(s["id"])
            if q is None:
                continue
            loc = s["text"][:8]
            if q["kind"] == "tf":
                out.append({"kind": "tf", "half": side, "locator": loc, "answer": "○" if q["answer"] else "×"})
            elif q["kind"] == "choice":
                out.append({"kind": "choice", "half": side, "locator": loc, "answer": q["answer"]})
            else:
                out += [{"kind": b["src"], "half": side, "locator": loc, "answer": b["answer"]} for b in q["blanks"]]
    return out


def run(tmp_path: Path, capsys, blind: list, nn: int = 3) -> tuple[int, str]:
    (tmp_path / f"{nn:02d}.blind.json").write_text(json.dumps(blind, ensure_ascii=False), encoding="utf-8")
    code = diff_verify.main(["--pages", str(nn), "--blind-dir", str(tmp_path), "--data-dir", str(FIXTURES / "pages")])
    return code, capsys.readouterr().out


def find(blind: list[dict], answer: str) -> dict:
    return next(r for r in blind if r["answer"] == answer)


@pytest.mark.parametrize("nn", [1, 3])
def test_same_answers_have_no_mismatch(tmp_path: Path, capsys, nn: int) -> None:
    code, out = run(tmp_path, capsys, canonical_blind(PAGES[nn]), nn)
    assert code == 0, out
    assert "食い違い 0 件" in out


def test_counts_are_shown(tmp_path: Path, capsys) -> None:
    _, out = run(tmp_path, capsys, canonical_blind(PAGES[3]))
    assert "L 括弧・選択・○× 転記 7・盲読 7／赤字・手書きの答え 2（盲読の赤字・手書き 2）" in out


def test_forms_that_normalize_the_same_are_accepted(tmp_path: Path, capsys) -> None:
    """順不同の組は順を問わない。単位つき・別表記・カタカナ・選択肢の文・○× の書き方の違いも一致とみる"""
    blind = canonical_blind(PAGES[3])
    group = [r for r in blind if r["answer"] in ("炭水化物", "タンパク質", "脂質")]
    for r, a in zip(group, ["脂質", "たんすいかぶつ", "たんぱく質"]):
        r["answer"] = a
    find(blind, "10")["answer"] = "１０％"
    find(blind, "A")["answer"] = "ヒト"
    find(blind, "1〜2")["answer"] = "体重の1-2%"           # 赤字は盲読の語に含まれていればよい
    blind.append({"kind": "red", "half": "L", "locator": "どこか", "answer": "嗜好性"})   # 問にしなかった赤字（転記の文にある）
    code, out = run(tmp_path, capsys, blind)
    assert code == 0, out
    tf = canonical_blind(PAGES[1])
    for r, a in zip(tf, ["false", "〇", True]):
        r["answer"] = a
    code, out = run(tmp_path, capsys, tf, 1)
    assert code == 0, out


@pytest.mark.parametrize(("change", "expected"), [
    (lambda b: find(b, "保存").update(answer="保管"), "答えが違う    転記 03L-q02 ①「保存」 ／ 盲読 「保管」"),
    (lambda b: b.remove(find(b, "定量")), "転記にだけある    03L-q04 ①「定量」"),
    (lambda b: b.insert(0, {"kind": "paren", "half": "L", "locator": "x", "answer": "余計"}), "盲読にだけある    「余計」"),
    (lambda b: b.remove(find(b, "自由採食")), "盲読の赤字・手書きに無い答え    03L-q05 ①「自由採食」"),
    (lambda b: find(b, "A").update(answer="B"), "答えが違う    転記 03L-q06「A ヒト」"),
    (lambda b: b.append({"kind": "note", "half": "L", "answer": "?"}), "盲読の記録の形が違う"),
    (lambda b: b.append({"kind": "paren", "half": "R", "locator": "x", "answer": "右"}), "盲読にある半面 R が転記に無い"),
])
def test_mismatches_are_reported(tmp_path: Path, capsys, change, expected: str) -> None:
    blind = canonical_blind(PAGES[3])
    change(blind)
    code, out = run(tmp_path, capsys, blind)
    assert code == 1
    assert expected in out
    assert "食い違い 1 件" in out


def test_missing_blind_file_is_a_failure(tmp_path: Path, capsys) -> None:
    code = diff_verify.main(["--pages", "3", "--blind-dir", str(tmp_path), "--data-dir", str(FIXTURES / "pages")])
    assert code == 1
    assert "ファイルが無い" in capsys.readouterr().out


def test_tf_wrong_answer(tmp_path: Path, capsys) -> None:
    blind = canonical_blind(PAGES[1])
    blind[0]["answer"] = "○"
    code, out = run(tmp_path, capsys, blind, 1)
    assert code == 1 and "答えが違う    転記 01L-q01「×」 ／ 盲読 「○」" in out


@pytest.mark.parametrize(("hand", "code", "expected"), [
    (["ビタミン"], 0, "食い違い 0 件"),
    ([], 1, "盲読の赤字・手書きに無い答え    03L-q03 組の追加の正解「ビタミン」"),
])
def test_group_extra_is_checked_like_hand_writing(tmp_path: Path, capsys, hand: list[str], code: int, expected: str) -> None:
    """順不同の組の追加の正解（src: hand）は、盲読の手書きの記録に含まれていれば一致、無ければ食い違い"""
    page = json.loads(json.dumps(PAGES[3]))
    q = next(q for q in page["halves"]["L"]["questions"] if q["id"] == "03L-q03")
    q["extra"] = [{"group": 1, "answer": "ビタミン", "also": [], "src": "hand", "unsure": None}]
    data_dir, blind_dir = tmp_path / "data", tmp_path / "blind"
    data_dir.mkdir()
    blind_dir.mkdir()
    (data_dir / "03.json").write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    blind = canonical_blind(PAGES[3]) + [{"kind": "hand", "half": "L", "locator": "右の書き込み", "answer": a} for a in hand]
    (blind_dir / "03.blind.json").write_text(json.dumps(blind, ensure_ascii=False), encoding="utf-8")
    got = diff_verify.main(["--pages", "3", "--blind-dir", str(blind_dir), "--data-dir", str(data_dir)])
    out = capsys.readouterr().out
    assert got == code and expected in out


@pytest.mark.parametrize(("record", "code"), [
    ({"kind": "hand", "half": "L", "locator": "余白", "answer": "腸内細菌"}, 1),     # 転記のどこにも無い手書き＝写し忘れ
    ({"kind": "red", "half": "L", "locator": "余白", "answer": "腸内細菌"}, 1),      # 赤字も同じ
    ({"kind": "hand", "half": "L", "locator": "余白", "answer": "保存・腸内細菌"}, 1),   # まとめて書いた記録は語ごとに探す
])
def test_blind_only_hand_or_red_is_an_omission(tmp_path: Path, capsys, record: dict, code: int) -> None:
    """盲読にだけある赤字・手書きは、転記の半面のどこにも字が無ければ写し忘れとして食い違いにする"""
    got, out = run(tmp_path, capsys, canonical_blind(PAGES[3]) + [record])
    assert got == code
    assert "転記に無い赤字・手書き（写し忘れ）" in out and "（無い語: 腸内細菌）" in out


def test_blind_only_hand_found_in_transcribed_text_is_not_an_omission(tmp_path: Path, capsys) -> None:
    """問にしなかった赤字・手書きでも、転記の文（空欄は答えで埋める）か問にしなかった手書きに字があれば写し忘れではない"""
    half = PAGES[3]["halves"]["L"]
    words = [s["text"].split("{{")[0][-4:] for s in half["sents"] if s["text"].split("{{")[0][-4:].strip()]
    extra = [{"kind": "hand", "half": "L", "locator": "文の中", "answer": words[0]}]
    extra += [{"kind": "hand", "half": "L", "locator": "余白", "answer": h["text"]} for h in half["hand_skipped"]]
    code, out = run(tmp_path, capsys, canonical_blind(PAGES[3]) + extra)
    assert code == 0, out

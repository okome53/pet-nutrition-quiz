#!/usr/bin/env python3
"""盲読（work/verify/NN.blind.json）と転記（data/pages/NN.json）を突き合わせ、食い違いを出す。

使い方: python3 scripts/diff_verify.py --pages 1-6 [--blind-dir work/verify] [--data-dir data/pages]
食い違いが 1 つでもあれば終了コード 1、無ければ 0。--pages で選んだページに盲読か転記が無いのも食い違いに数える。

盲読の形は data/SCHEMA.md の「盲読」。[{"kind": paren|red|hand|choice|tf, "half": "L", "locator": 前後の数語, "answer": 答え}]
- 括弧（paren）・選択（choice）・○×（tf）は、半面ごとに印刷の順に並べて突き合わせる（最長の一致で並べ、残りを食い違いにする）。
  同じとみなすのは normalize のあと answer か also（単位つきの形も）と同じとき。順不同の組の中では順を問わない。
  選択は記号でも選択肢の文でもよい。○× は ○ 〇 × ✕ や true / false を読む
- 赤字（red）・手書き（hand）の空欄は Claude が文の中から語を選ぶので、盲読の赤字・手書きの記録のどれかに、その答えが含まれていれば一致。
  含まれていない空欄を食い違いにする
- 写し忘れ: 盲読の赤字・手書きの記録は、転記の半面のどこか（空欄を答えで埋めた文・組の追加の正解・問にしなかった手書き）に
  その字が入っていなければ食い違いにする（転記が赤字・手書きを丸ごと写していない）。
  「A、D、E、K」のようにまとめて書いた記録は、読点・中黒・スラッシュで区切った語ごとに探す
- 順不同の組の追加の正解（extra）も、src が paren なら括弧と同じ並びで、red・hand なら赤字・手書きと同じやり方で突き合わせる
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from common import accepted_forms, circled, normalize, parse_pages

REPO_ROOT = Path(__file__).resolve().parent.parent
STRICT = ("paren", "choice", "tf")
LOOSE = ("red", "hand")
TF_WORDS = {"○": "○", "〇": "○", "o": "○", "まる": "○", "true": "○", "×": "×", "✕": "×", "✗": "×", "x": "×",
            "ばつ": "×", "false": "×"}


@dataclass
class Slot:
    """突き合わせる 1 つの答え。forms は比べる形、group_forms は同じ順不同の組の全員分（組でなければ forms と同じ）"""
    show: str
    forms: set[str]
    group_forms: set[str] = field(default_factory=set)


def tf_form(answer) -> str:
    if isinstance(answer, bool):
        return "○" if answer else "×"
    return TF_WORDS.get(normalize(str(answer)), normalize(str(answer)))


def data_slots(half: dict) -> tuple[list[Slot], list[Slot]]:
    """転記の半面を、（括弧・選択・○× の並び, 赤字・手書きの答え）にする。文の順・空欄の順（組の追加の正解は問の空欄の後）"""
    by_sent = {q["sent"]: q for q in half["questions"]}
    strict, loose = [], []
    for s in half["sents"]:
        q = by_sent.get(s["id"])
        if q is None:
            continue
        if q["kind"] == "tf":
            strict.append(Slot(f"{q['id']}「{tf_form(q['answer'])}」", {tf_form(q["answer"])}))
            continue
        if q["kind"] == "choice":
            t = next(c["t"] for c in q["choices"] if c["k"] == q["answer"])
            strict.append(Slot(f"{q['id']}「{q['answer']} {t}」", {normalize(q["answer"]), normalize(t)}))
            continue
        own = {b["k"]: accepted_forms(b) for b in q["blanks"]}
        extra = q.get("extra", [])
        pools = [set().union(*(own[x] for x in g), *(accepted_forms(x) for x in extra if x["group"] == gi))
                 for gi, g in enumerate(q["groups"], 1)]
        peers = {k: pool for g, pool in zip(q["groups"], pools) for k in g}
        for b in q["blanks"]:
            slot = Slot(f"{q['id']} {circled(b['k'])}「{b['answer']}」", own[b["k"]], peers.get(b["k"], own[b["k"]]))
            (strict if b["src"] == "paren" else loose).append(slot)
        for x in extra:   # 組の追加の正解も、書かれた所（src）に合わせて突き合わせる
            slot = Slot(f"{q['id']} 組の追加の正解「{x['answer']}」", accepted_forms(x), pools[x["group"] - 1])
            (strict if x["src"] == "paren" else loose).append(slot)
    return strict, loose


def blind_slots(records: list) -> tuple[dict[str, list[Slot]], dict[str, list[str]], list[str]]:
    """盲読を半面ごとに（括弧・選択・○× の並び, 赤字・手書きの答えの一覧）にする。形の違う記録は 3 つ目に返す"""
    strict: dict[str, list[Slot]] = {}
    loose: dict[str, list[str]] = {}
    bad = []
    for r in records:
        if not isinstance(r, dict) or r.get("kind") not in STRICT + LOOSE or r.get("half") not in ("L", "R", "F") \
                or r.get("answer") in (None, ""):
            bad.append(f"盲読の記録の形が違う（kind・half・answer が要る）: {json.dumps(r, ensure_ascii=False)[:80]}")
            continue
        where = str(r.get("locator") or "")[:24]
        if r["kind"] in LOOSE:
            loose.setdefault(r["half"], []).append(normalize(str(r["answer"])))
            continue
        form = tf_form(r["answer"]) if r["kind"] == "tf" else normalize(str(r["answer"]))
        strict.setdefault(r["half"], []).append(Slot(f"「{r['answer']}」 {where}", {form}, {form}))
    return strict, loose, bad


def half_text(half: dict) -> str:
    """転記の半面に写した字を 1 つにつなぐ（空欄は答えで埋める。組の追加の正解・問にしなかった手書きも入れる）。normalize 済み"""
    answers = {f"{q['id']}.{b['k']}": b["answer"] for q in half["questions"] if q["kind"] == "fill" for b in q["blanks"]}
    parts = [re.sub(r"\{\{b:([^{}]*)\}\}", lambda m: answers.get(m.group(1), ""), s["text"]) for s in half["sents"]]
    parts += [x["answer"] for q in half["questions"] for x in q.get("extra", [])]
    parts += [h["text"] for h in half.get("hand_skipped", [])]
    return "\n".join(normalize(p) for p in parts)


def matches(b: Slot, d: Slot) -> bool:
    return bool(b.forms & d.forms or b.forms & d.group_forms)


def align(blind: list[Slot], data: list[Slot]) -> list[tuple[Slot | None, Slot | None]]:
    """最長の一致で並べ、一致しなかった組だけを返す（(盲読, 転記)。片方が None なら片方にだけある）"""
    n, m = len(blind), len(data)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            table[i][j] = table[i + 1][j + 1] + 1 if matches(blind[i], data[j]) else max(table[i + 1][j], table[i][j + 1])
    out, gap_b, gap_d = [], [], []
    i = j = 0
    while i < n and j < m:
        if matches(blind[i], data[j]) and table[i][j] == table[i + 1][j + 1] + 1:
            out += _pair(gap_b, gap_d)
            gap_b, gap_d = [], []
            i, j = i + 1, j + 1
        elif table[i + 1][j] >= table[i][j + 1]:
            gap_b.append(blind[i])
            i += 1
        else:
            gap_d.append(data[j])
            j += 1
    return out + _pair(gap_b + blind[i:], gap_d + data[j:])


def _pair(gap_b: list[Slot], gap_d: list[Slot]) -> list[tuple[Slot | None, Slot | None]]:
    k = min(len(gap_b), len(gap_d))
    return [(gap_b[i], gap_d[i]) for i in range(k)] + [(b, None) for b in gap_b[k:]] + [(None, d) for d in gap_d[k:]]


def describe(b: Slot | None, d: Slot | None) -> str:
    if b is None:
        return f"転記にだけある    {d.show}"
    if d is None:
        return f"盲読にだけある    {b.show}"
    return f"答えが違う    転記 {d.show} ／ 盲読 {b.show}"


def compare_page(blind_raw, page: dict) -> tuple[list[str], list[str]]:
    """1 ページを比べる。返すのは（食い違いの行, 半面ごとの数の行）"""
    if not isinstance(blind_raw, list):
        return ["盲読の形が違う（記録の配列にする）"], []
    b_strict, b_loose, lines = blind_slots(blind_raw)
    b_raw: dict[str, list[tuple[str, str]]] = {}
    for r in blind_raw:
        if isinstance(r, dict) and r.get("kind") in LOOSE and r.get("half") in ("L", "R", "F") and r.get("answer") not in (None, ""):
            b_raw.setdefault(r["half"], []).append((str(r["answer"]), normalize(str(r["answer"]))))
    counts = []
    halves = page.get("halves") or {}
    for side in sorted(set(halves) | set(b_strict) | set(b_loose)):
        if side not in halves:
            lines.append(f"{side}: 盲読にある半面 {side} が転記に無い")
            continue
        strict, loose = data_slots(halves[side])
        blind = b_strict.get(side, [])
        lines += [f"{side}: {describe(b, d)}" for b, d in align(blind, strict)]
        seen = b_loose.get(side, [])
        for d in loose:
            if not any(f and f in text for f in d.forms for text in seen):
                lines.append(f"{side}: 盲読の赤字・手書きに無い答え    {d.show}")
        written = half_text(halves[side])
        for raw, text in b_raw.get(side, []):
            missing = [w for w in re.split(r"[、,，・/／]+", text) if w and w not in written]
            if missing:
                lines.append(f"{side}: 転記に無い赤字・手書き（写し忘れ）    「{raw}」（無い語: {'・'.join(missing)}）")
        counts.append(f"{side} 括弧・選択・○× 転記 {len(strict)}・盲読 {len(blind)}／赤字・手書きの答え {len(loose)}"
                      f"（盲読の赤字・手書き {len(seen)}）")
    return lines, counts


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, f"ファイルが無い: {path}"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"{path} を JSON として読めない（{exc}）"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="盲読と転記の答えを突き合わせる")
    ap.add_argument("--pages", help="比べるページ（例: 1-6）。省くと盲読ファイルのあるページすべて")
    ap.add_argument("--blind-dir", type=Path, default=REPO_ROOT / "work" / "verify")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data" / "pages")
    args = ap.parse_args(argv)
    try:
        pages = parse_pages(args.pages) if args.pages else sorted(int(p.name[:2]) for p in args.blind_dir.glob("[0-9][0-9].blind.json"))
    except ValueError as exc:
        print(f"--pages: {exc}", file=sys.stderr)
        return 2
    total = 0
    for nn in pages:
        blind, err = _read(args.blind_dir / f"{nn:02d}.blind.json")
        page, err2 = _read(args.data_dir / f"{nn:02d}.json")
        if err or err2 or not isinstance(page, dict):
            lines, counts = [err or err2 or "転記の形が違う"], []
        else:
            try:
                lines, counts = compare_page(blind, page)
            except (KeyError, TypeError, StopIteration) as exc:   # 転記が検査（build.py）を通っていない
                lines, counts = [f"転記を読めない（先に python3 scripts/build.py --partial で検査する: {exc!r}）"], []
        total += len(lines)
        print(f"p{nn:02d}: {' ／ '.join(counts) or '比べられない'}。食い違い {len(lines)}")
        for line in lines:
            print(f"  {line}")
    print(f"{len(pages)} ページを比べた。食い違い {total} 件")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())

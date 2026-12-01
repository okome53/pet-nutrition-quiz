#!/usr/bin/env python3
"""data/pages/*.json と data/related/*.json → docs/questions.js（アプリが読むデータ）と data/review.md（本人に確かめてもらう一覧）。

使い方:
  python3 scripts/build.py              # 本番。34 ページがそろっていること
  python3 scripts/build.py --partial    # ある分だけ（転記の途中）
  python3 scripts/build.py --all        # 手元確認用。関連文の行が無い問も出す（この questions.js はコミットしない）
  python3 scripts/build.py --partial --pages 1-6   # 読むページを選ぶ

- 全件を検査し、1 件でも崩れていれば見つけた問題をすべて標準エラーに出して終了コード 1。そのときは何も書き出さない
- アプリに入れるのは、転記の済んだページの問のうち、data/related に行がある問（行の中身は null でもよい）。
  行の無い問は出さず、data/review.md と標準出力に出す
- 章ごとの状態（CHAPTER_STATUS）も書く。その章に属しうる半面（白紙でなく、data/page_map.json の chapter か others に
  その章がある半面）のうち、まだ読み込んでいないものがあれば partial（転記中）、無ければ complete
- 前回の docs/questions.js にあった問 ID が無くなったら警告する（記録はこの ID で残るため）
決まりの正は data/SCHEMA.md。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import doubled
from common import CHAPTER_NAMES, CHAPTER_SLUGS, PAGE_COUNT, normalize, parse_pages
from review import render_review
from shapes import is_text, key_errors
from validate import MARKER_RE, QUESTION_ID_RE, SENT_ID_RE, check_page, check_page_map, content_sides, filled

REPO_ROOT = Path(__file__).resolve().parent.parent
PAGE_FILE_RE = re.compile(r"\d{2}\.json")
OLD_ID_RE = re.compile(r'"id":"(\d{2}[LRF]-q\d{2,3})"')
VIA_MIN = 2


# ---------------------------------------------------------------- 読み込み


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, f"ファイルが無い: {path}"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"{path.name}: JSON として読めない（{exc}）"


def read_pages(src: Path, wanted: set[int] | None) -> tuple[list[tuple[str, object]], list[str]]:
    pages, errors = [], []
    for path in sorted(src.glob("*.json")) if src.is_dir() else []:
        if not PAGE_FILE_RE.fullmatch(path.name):
            errors.append(f"{path.name}: ファイル名はページ番号 2 桁（例 03.json）にする")
        elif wanted is None or int(path.name[:2]) in wanted:
            data, err = read_json(path)
            errors += [err] if err else []
            pages.append((path.name, data))
    return pages, errors


def read_dict_files(src: Path) -> tuple[dict[str, dict], list[str]]:
    """data/related/<章>.json を {章: 中身} にする"""
    out, errors = {}, []
    for path in sorted(src.glob("*.json")) if src.is_dir() else []:
        data, err = read_json(path)
        if err:
            errors.append(err)
        elif path.stem not in CHAPTER_SLUGS:
            errors.append(f"related/{path.name}: ファイル名は章の slug（s1〜s18）にする")
        elif not isinstance(data, dict):
            errors.append(f"related/{path.name}: {{\"問ID\": {{\"sent\": 文ID, \"via\": 語}} | null}} の形にする")
        else:
            out[path.stem] = data
    return out, errors


def read_allow(path: Path) -> tuple[dict[str, str], list[str]]:
    if not path.exists():
        return {}, []
    data, err = read_json(path)
    if err:
        return {}, [err]
    if not isinstance(data, dict) or not all(isinstance(v, str) and v.strip() for v in data.values()):
        return {}, [f"{path.name} は {{\"問ID.k\": \"理由\"}} の形にする"]
    return data, []


# ---------------------------------------------------------------- 検査と索引


def build_model(pages: list[tuple[str, object]], page_map: dict) -> tuple[dict, list[str]]:
    """検査を通った半面と、文・問の索引。問の章は「問の chapter → 文の chapter → 半面の既定」の順で決め（主の章）、
    ○× の半面（layout: tf）の問は半面の既定の章（○× 問題）にも入る"""
    errors, halves = [], []
    for name, data in pages:
        errs = check_page(name, data, page_map)
        errors += errs
        if not errs:
            for side in content_sides(page_map, data["page"]):
                hid = f"{data['page']:02d}{side}"
                halves.append({"hid": hid, "page": data["page"], "side": side, "entry": page_map[hid], **data["halves"][side]})
    sents, questions, answers = {}, [], {}
    for h in sorted(halves, key=lambda h: h["hid"]):
        for i, s in enumerate(h["sents"]):
            sents[s["id"]] = {"s": s, "half": h, "i": i}
        for q in h["questions"]:
            sent = sents[q["sent"]]["s"]
            default = h["entry"]["chapter"]
            primary = q.get("chapter") or sent.get("chapter") or default
            extra = [default] if h["entry"]["layout"] == "tf" and default != primary else []
            questions.append({"q": q, "half": h, "sent": sent, "primary": primary, "chapters": [primary, *extra]})
            if q["kind"] == "fill":
                answers.update({f"{q['id']}.{b['k']}": b["answer"] for b in q["blanks"]})
    return {"halves": halves, "sents": sents, "questions": questions, "answers": answers}, errors


def neighbors(model: dict, sid: str) -> tuple[str | None, str | None]:
    """同じ半面で、見出し（head）が同じ前後の文"""
    at = model["sents"][sid]
    half, i, head = at["half"], at["i"], at["s"]["head"]
    prev = half["sents"][i - 1]["id"] if i > 0 and half["sents"][i - 1]["head"] == head else None
    nxt = half["sents"][i + 1]["id"] if i + 1 < len(half["sents"]) and half["sents"][i + 1]["head"] == head else None
    return prev, nxt


def _check_row(where: str, rec: dict, row, model: dict, on_disk: set[int]) -> tuple[str | None, list[str]]:
    """関連文の 1 行。返すのは（"unchecked"＝読み込んでいないページの文なので確かめていない | None, 問題）"""
    errors = key_errors(where, row, {"sent", "via"})
    if errors:
        return None, errors
    sid, via = row["sent"], row["via"]
    if not (isinstance(sid, str) and SENT_ID_RE.fullmatch(sid)):
        return None, [f"{where}: sent は文の ID（例 12R-s04）"]
    own = rec["sent"]["id"]
    if sid not in model["sents"]:
        if int(sid[:2]) in on_disk:
            return "unchecked", []
        return None, [f"{where}: 関連文 {sid} が無い（そのページがまだ転記されていない）"]
    if sid == own or sid in neighbors(model, own):
        return None, [f"{where}: 関連文 {sid} は問の文・前後の文（解説に既に出る）なので指せない"]
    if int(sid[:2]) == rec["half"]["page"]:
        return None, [f"{where}: 関連文 {sid} は問と同じ PDF ページにある（別のページの文にする）"]
    if not is_text(via) or len(normalize(via)) < VIA_MIN:
        return None, [f"{where}: via は両方の文に入っている {VIA_MIN} 文字以上の語"]
    for label, s in (("問の文", rec["sent"]), ("関連文", model["sents"][sid]["s"])):
        if normalize(via) not in normalize(filled(s["text"], model["answers"])):
            errors.append(f"{where}: via「{via}」が{label} {s['id']} に入っていない")
    return None, errors


def check_related(related: dict[str, dict], model: dict, on_disk: set[int]) -> tuple[dict, set[str], list[str]]:
    """data/related の行を確かめる。返すのは（{問ID: {"sent", "via"} | None}, 確かめていない問 ID, 問題）"""
    by_id = {r["q"]["id"]: r for r in model["questions"]}
    loaded = {h["page"] for h in model["halves"]}
    rows, unchecked, errors = {}, set(), []
    for slug, data in sorted(related.items()):
        for qid, row in data.items():
            where = f"related/{slug}.json の {qid}"
            rec = by_id.get(qid)
            if rec is None:
                if not QUESTION_ID_RE.fullmatch(qid) or int(qid[:2]) in loaded:
                    errors.append(f"{where}: そういう問が無い")
                continue
            if rec["primary"] != slug:
                errors.append(f"{where}: この問の章は {rec['primary']}（related/{rec['primary']}.json に書く）")
                continue
            state, errs = (None, []) if row is None else _check_row(where, rec, row, model, on_disk)
            errors += errs
            rows[qid] = None if state == "unchecked" or row is None else row
            if state == "unchecked":
                unchecked.add(qid)
    return rows, unchecked, errors


def missing_halves(model: dict, page_map: dict) -> dict[str, list[str]]:
    """章ごとの、まだ読み込んでいない半面。その章に属しうる半面＝白紙でなく、page_map の chapter か others にその章がある。
    1 つでもあれば、その章は転記中（--pages で読まなかったページの半面も数える）"""
    have = {h["hid"] for h in model["halves"]}
    out: dict[str, list[str]] = {slug: [] for slug in CHAPTER_SLUGS}
    for hid, e in sorted(page_map.items()):
        if e["layout"] != "blank" and hid not in have:
            for slug in (e["chapter"], *e["others"]):
                out[slug].append(hid)
    return out


def _some(ids: list[str]) -> str:
    """「3（03L-q01・03L-q02・03L-q04）」。6 つ目からは … にする"""
    return f"{len(ids)}（{'・'.join(ids[:5])}{' …' if len(ids) > 5 else ''}）"


# ---------------------------------------------------------------- 書き出し


def _question_out(rec: dict, model: dict, rows: dict) -> dict:
    q, h = rec["q"], rec["half"]
    prev, nxt = neighbors(model, q["sent"])
    unsure = bool(q["unsure"]) or any(b["unsure"] for b in q.get("blanks", []))
    out = {"id": q["id"], "kind": q["kind"], "chapters": rec["chapters"], "sent": q["sent"], "prev": prev, "next": nxt,
           "page": h["page"], "side": h["side"], "unsure": unsure, "related": rows.get(q["id"])}
    if q["kind"] == "fill":
        out["blanks"] = [{k: b[k] for k in ("k", "answer", "also", "unit")} for b in q["blanks"]]
        out["groups"] = q["groups"]
    elif q["kind"] == "choice":
        out.update(choices=q["choices"], answer=q["answer"])
    else:
        out["answer"] = q["answer"]
    return out


def app_data(model: dict, rows: dict, missing: dict[str, list[str]], show_all: bool) -> dict:
    """アプリに渡すもの。問は関連文の行があるものだけ（show_all なら全部）。章は問が 1 つ以上ある章だけで、
    状態は転記中（partial）か済み（complete）。文は問・前後・関連文の分だけ"""
    questions = [_question_out(rec, model, rows) for rec in model["questions"] if show_all or rec["q"]["id"] in rows]
    need = {sid for q in questions for sid in (q["sent"], q["prev"], q["next"], (q["related"] or {}).get("sent")) if sid}
    sents = {}
    for sid in sorted(need):
        at = model["sents"][sid]
        sents[sid] = {"head": at["s"]["head"], "text": at["s"]["text"], "page": at["half"]["page"], "side": at["half"]["side"]}
    refs = {ref for s in sents.values() for ref in MARKER_RE.findall(s["text"])}
    used = [c for c in CHAPTER_SLUGS if any(c in q["chapters"] for q in questions)]
    return {"CHAPTERS": [{"slug": c, "name": CHAPTER_NAMES[c]} for c in used],
            "CHAPTER_STATUS": {c: "partial" if missing[c] else "complete" for c in used}, "SENTS": sents,
            "ANSWERS": {ref: model["answers"][ref] for ref in sorted(refs)}, "QUESTIONS": questions}


def report(model: dict, rows: dict, data: dict, missing: dict[str, list[str]], show_all: bool) -> None:
    """標準出力に、転記中の章と、関連文の行が無いので出さない問（問の主の章ごと）を出す"""
    for slug, state in data["CHAPTER_STATUS"].items():
        if state == "partial":
            print(f"転記中の章: {slug} {CHAPTER_NAMES[slug]} — 転記していない半面 {_some(missing[slug])}")
    held: dict[str, list[str]] = {}
    for rec in model["questions"]:
        if rec["q"]["id"] not in rows:
            held.setdefault(rec["primary"], []).append(rec["q"]["id"])
    for slug in (c for c in CHAPTER_SLUGS if c in held):
        label = "--all で出した問" if show_all else "出さない問"
        print(f"{label}: {slug} {CHAPTER_NAMES[slug]} — 関連文の行が無い問 {_some(held[slug])}")


def _js_value(value) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def to_js(data: dict) -> str:
    """<script src> で読む JS。`<` を \\u003c にして `</script` や `<!--` で抜け出せないようにする"""
    return "".join(f"const {name} = {_js_value(value)};\n" for name, value in data.items())


def write_outputs(outputs: list[tuple[Path, str]]) -> None:
    """全部を一時ファイルに書き終えてから置き換える。途中で失敗したら一時ファイルを消す"""
    staged: list[tuple[str, Path]] = []
    try:
        for path, content in outputs:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
            staged.append((tmp, path))
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
            os.chmod(tmp, 0o644)  # mkstemp は 600 で作る。公開物なので通常のファイルと同じ権限にそろえる
        for tmp, path in staged:
            os.replace(tmp, path)
    finally:
        for tmp, _ in staged:
            Path(tmp).unlink(missing_ok=True)


def vanished_ids(old_js: Path, now: set[str], pages: set[int] | None) -> list[str]:
    """前回の questions.js にあって今回無い問 ID。--pages のときは、そのページの ID だけを比べる"""
    try:
        old = set(OLD_ID_RE.findall(old_js.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return []
    return sorted(x for x in old - now if pages is None or int(x[:2]) in pages)


# ---------------------------------------------------------------- 本体


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="転記のデータからクイズのデータを作る（検査に落ちたら何も書かない）")
    parser.add_argument("--src", type=Path, default=REPO_ROOT / "data" / "pages")
    parser.add_argument("--related", type=Path, default=REPO_ROOT / "data" / "related")
    parser.add_argument("--page-map", type=Path, default=REPO_ROOT / "data" / "page_map.json")
    parser.add_argument("--doubled-allow", type=Path, default=REPO_ROOT / "data" / "doubled_allow.json",
                        help="二重の表記を認める空欄の一覧（{\"問ID.k\": \"理由\"}）")
    parser.add_argument("--out-js", type=Path, default=REPO_ROOT / "docs" / "questions.js")
    parser.add_argument("--review", type=Path, default=REPO_ROOT / "data" / "review.md")
    parser.add_argument("--partial", action="store_true", help="34 ページがそろっていなくても通す")
    parser.add_argument("--all", action="store_true", help="手元確認用。関連文の行が無い問も出す（--partial を含む）")
    parser.add_argument("--pages", help="読むページ（例: 1-6）。省くと全部")
    return parser.parse_args(argv)


def fail(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print(f"検査で {len(errors)} 件の問題が見つかった。何も書き出していない。", file=sys.stderr)
    return 1


def load(args: argparse.Namespace, wanted: set[int] | None) -> tuple[dict, dict, set[str], list[str]]:
    """読み込みと検査。返すのは（索引, 関連文の行, 確かめていない関連文の問, 問題）"""
    page_map, err = read_json(args.page_map)
    errors = [err] if err else check_page_map(page_map)
    if errors:
        return {}, {}, set(), errors
    pages, errors = read_pages(args.src, wanted)
    related, errs = read_dict_files(args.related)
    allow, errs2 = read_allow(args.doubled_allow)
    errors += errs + errs2
    if errors:
        return {}, {}, set(), errors
    model, errors = build_model(pages, page_map)
    model["page_map"] = page_map
    if not (args.partial or args.all):
        have = {d.get("page") for _, d in pages if isinstance(d, dict)}
        missing = [p for p in sorted(wanted or range(1, PAGE_COUNT + 1)) if p not in have and content_sides(page_map, p)]
        if missing:
            errors.append(f"ページがない（転記の途中なら --partial）: {missing}")
    errors += doubled.check(model["halves"], allow, args.doubled_allow.name) if not errors else []
    on_disk = {int(p.name[:2]) for p in args.src.glob("[0-9][0-9].json")} if args.src.is_dir() else set()
    rows, unchecked, errs = check_related(related, model, on_disk) if not errors else ({}, set(), [])
    return model, rows, unchecked, errors + errs


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        wanted = set(parse_pages(args.pages)) if args.pages else None
    except ValueError as exc:
        return fail([f"--pages: {exc}"])
    model, rows, unchecked, errors = load(args, wanted)
    if errors:
        return fail(errors)
    missing = missing_halves(model, model["page_map"])
    data = app_data(model, rows, missing, args.all)
    review, counts = render_review(model, rows)
    for x in vanished_ids(args.out_js, {q["id"] for q in data["QUESTIONS"]}, wanted):
        print(f"警告: 前回の {args.out_js.name} にあった問 {x} が無くなった（その ID の記録は使われなくなる）", file=sys.stderr)
    for qid in sorted(unchecked):
        print(f"警告: {qid} の関連文は読み込んでいないページの文なので確かめていない（今回は出さない）", file=sys.stderr)
    report(model, rows, data, missing, args.all)
    if args.all:
        print("注意: --all は関連文の行が無い問も出す。この docs/questions.js はコミットしない", file=sys.stderr)
    try:
        write_outputs([(args.out_js, to_js(data)), (args.review, review)])
    except OSError as exc:
        return fail([f"書き出しに失敗した: {exc}"])
    partial = sum(s == "partial" for s in data["CHAPTER_STATUS"].values())
    print(f"{len(model['halves'])} 半面・問 {len(model['questions'])}（アプリに入れた問 {len(data['QUESTIONS'])}・"
          f"章 {len(data['CHAPTERS'])}・うち転記中 {partial}）・{counts} を書き出した: {args.out_js} / {args.review}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

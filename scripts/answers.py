"""空欄の答えの検査（別表記・順不同の組・組の追加の正解）。scripts/validate.py が呼ぶ。決まりの正は data/SCHEMA.md。

組の追加の正解（extra）は、順不同の組に、欄の数より多い正解の候補を足すもの（「3つ答えよう」に資料が 5 つ挙げているとき）。
採点では、組の欄の答えと追加の正解をまとめて候補にし、入力と候補の対応が最大になるように当てる（docs/core.js の gradeFill）。
同じ語を 2 つの欄に書いても ○ が 1 つになるよう、組の中の候補どうしで認める形が重ならないことをここで確かめる。
"""

from __future__ import annotations

from common import accepted_forms, normalize
from shapes import is_text, is_text_or_none, key_errors

EXTRA_KEYS = {"group", "answer", "also", "src", "unsure"}
BLANK_SRCS = ("paren", "red", "hand")


def check_also(where: str, x: dict) -> list[str]:
    """別表記（also）。答え・ほかの別表記と同じ形になるものは登録しない（unit があれば単位つきの形も比べる）"""
    also = x["also"]
    if not isinstance(also, list) or not all(is_text(a) for a in also):
        return [f"{where}: also は空でない文の配列"]
    unit = x.get("unit") if is_text(x.get("unit")) else ""
    seen = {normalize(x["answer"]), normalize(x["answer"] + unit)}
    errors = []
    for a in also:
        if normalize(a) in seen:
            errors.append(f"{where}: 別表記「{a}」は答え・ほかの別表記と同じ形になる（カタカナ↔ひらがな・全角半角・単位は自動でそろうので登録不要）")
        seen |= {normalize(a), normalize(a + unit)}
    return errors


def check_groups(where: str, groups, ks: list[int]) -> list[str]:
    if not isinstance(groups, list):
        return [f"{where}: groups は順不同の組（k の配列）の配列"]
    used: set[int] = set()
    errors = []
    for g in groups:
        if not (isinstance(g, list) and len(g) >= 2 and all(isinstance(k, int) and not isinstance(k, bool) for k in g)
                and len(set(g)) == len(g)):
            errors.append(f"{where}: 順不同の組 {g!r} は重複のない 2 つ以上の k")
            continue
        if not set(g) <= set(ks):
            errors.append(f"{where}: 順不同の組 {g} にこの問に無い k がある")
        if used & set(g):
            errors.append(f"{where}: k {sorted(used & set(g))} が 2 つの組に入っている")
        used |= set(g)
    return errors


def _check_extra_item(where: str, x, n_groups: int) -> list[str]:
    errors = key_errors(where, x, EXTRA_KEYS)
    if errors:
        return errors
    g = x["group"]
    if not (isinstance(g, int) and not isinstance(g, bool) and 1 <= g <= n_groups):
        errors.append(f"{where}: group は順不同の組の番号（groups の 1 つ目が 1。この問の組は {n_groups} つ）")
    if not is_text(x["answer"]):
        return errors + [f"{where}: answer が空"]
    if x["src"] not in BLANK_SRCS:
        errors.append(f"{where}: src は {'・'.join(BLANK_SRCS)} のどれか")
    if not is_text_or_none(x["unsure"]):
        errors.append(f"{where}: unsure は null か空でない文")
    return errors + check_also(where, x)


def _overlaps(where: str, q: dict) -> list[str]:
    """組の中の候補（欄の答えと追加の正解）どうしで、認める形が重ならないこと"""
    errors = []
    blanks = {b["k"]: b for b in q["blanks"]}
    for gi, g in enumerate(q["groups"], 1):
        cands = [(f"空欄 {k}", blanks[k]) for k in g]
        cands += [(f"追加の正解「{x['answer']}」", x) for x in q.get("extra", []) if x["group"] == gi]
        seen: dict[str, str] = {}
        for label, cand in cands:
            for form in sorted(accepted_forms(cand)):
                if form in seen:
                    errors.append(f"{where}: 組 {gi} の{label}と{seen[form]} は同じ形「{form}」になる（同じ語が 2 つの欄で ○ になる）")
                seen.setdefault(form, label)
    return errors


def check_extra(where: str, q: dict) -> list[str]:
    """組の追加の正解（任意のキー extra）と、組の中の候補の重なり。groups と blanks は検査済みであること"""
    errors = []
    if "extra" in q:
        extra = q["extra"]
        if not isinstance(extra, list) or not extra:
            return [f"{where}: extra は組の追加の正解の 1 つ以上の配列（無ければキーごと消す）"]
        for i, x in enumerate(extra, 1):
            errors += _check_extra_item(f"{where} の組の追加の正解 {i}", x, len(q["groups"]))
    return errors or _overlaps(where, q)

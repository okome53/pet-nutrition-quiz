"""空欄の答えと、文で空欄のすぐ前・すぐ後に印刷された文字の重なり（二重の表記）を見つける。scripts/build.py が呼ぶ。

例: 「水分が（{{b:03L-q02.1}}）%以下」に答え「10%」→ 解説で「10%）%以下」と 2 回出る。
答えは印刷の外の文字を除いた形（「10」）にし、括弧のすぐ後の単位は unit に書く（data/SCHEMA.md）。

比べ方（black-apron-quiz の scripts/doubled.py と同じ。全角半角・空白・大小・括弧の種類はそろえ、括弧そのものは外して比べる）:
- 後ろ: 答えの終わりが、空欄の直後の文字と 1 文字でも重なれば落とす。
  ただし直後が括弧書き（「（{{b:..}}（国名））」のようなヒント）のときは、答えがそのヒント全体で終わるときだけ落とす
- 前: 答えの頭が、空欄の直前の文字と 2 文字以上重なれば落とす。1 文字はかな以外（約・第 など）のときだけ
原文の都合で外せない空欄は data/doubled_allow.json に {"問ID.k": "理由"} で載せる。重なりが無くなった行は落とす。
"""

from __future__ import annotations

import re

from common import normalize
from validate import MARKER_RE

KANA_RE = re.compile(r"[぀-ヿ]")
HINT_RE = re.compile(r"\(([^()]*)\)")


def _core(text: str) -> str:
    return normalize(text).replace("(", "").replace(")", "")


def _after(text: str, end: int) -> str:
    return re.split(r"\{\{b:|\n", text[end:], maxsplit=1)[0]


def _before(text: str, start: int) -> str:
    return re.split(r"\}\}|\n", text[:start])[-1]


def overlap_after(answer: str, following: str) -> str:
    """答えの終わりと、空欄の直後の文字の重なり（無ければ ""）"""
    a, head = _core(answer), normalize(following)
    if head.startswith("("):
        hint = HINT_RE.match(head)
        inner = _core(hint.group(1)) if hint else ""
        return inner if inner and a.endswith(inner) else ""
    f = _core(following)
    ks = [k for k in range(1, min(len(a), len(f)) + 1) if a.endswith(f[:k])]
    return f[:max(ks)] if ks else ""


def overlap_before(answer: str, preceding: str) -> str:
    """答えの頭と、空欄の直前の文字の重なり（2 文字以上か、かな以外の 1 文字。無ければ ""）"""
    a, p = _core(answer), _core(preceding)
    ks = [k for k in range(1, min(len(a), len(p)) + 1) if a.startswith(p[-k:])]
    if not ks:
        return ""
    found = p[-max(ks):]
    return found if len(found) >= 2 or not KANA_RE.match(found) else ""


def find(halves: list[dict]) -> list[tuple[str, str, str, str]]:
    """（空欄 問ID.k, 答え, 前か後か, 重なった文字）の一覧"""
    out = []
    for half in halves:
        answers = {f"{q['id']}.{b['k']}": b["answer"] for q in half["questions"] if q["kind"] == "fill"
                   for b in q["blanks"]}
        for s in half["sents"]:
            text = s["text"]
            for m in MARKER_RE.finditer(text):
                answer = answers[m.group(1)]
                for side, found in (("後", overlap_after(answer, _after(text, m.end()))),
                                    ("前", overlap_before(answer, _before(text, m.start())))):
                    if found:
                        out.append((m.group(1), answer, side, found))
    return out


def check(halves: list[dict], allow: dict[str, str], allow_name: str) -> list[str]:
    """halves は検査を通った半面（{"hid", "sents", "questions", ...}）"""
    errors, flagged = [], set()
    for ref, answer, side, found in find(halves):
        flagged.add(ref)
        if ref not in allow:
            errors.append(f"{ref}: 答え「{answer}」の{'終わり' if side == '後' else '頭'}「{found}」が、文の空欄のすぐ{side}にも"
                          f"印刷されている（解説で 2 回出る）。答えは印刷の外の文字を除いた形にし、単位は unit、別の形は also へ。"
                          f"印刷されたヒントで外せないときは {allow_name} に理由を書く")
    loaded = {h["hid"] for h in halves}
    for ref in sorted(allow):
        if ref[:3] in loaded and ref not in flagged:
            errors.append(f"{allow_name}: {ref} は今は重なりが無い（この行を消す）")
    return errors

"""問の文の前後に出す文（前後の文）を選ぶ。scripts/build.py が呼ぶ。決まりの正は data/SCHEMA.md の「前後の文」。

- 括弧の問（fill）: 問の文と同じまとまりの文を、資料の順に、問の文の前と後ろに分けて出す（解く画面と解説の両方）。
  まとまりは同じ半面の中で決める。
  - head のある文: 同じ head の文すべて（続いていなくてもよい）。ただし文そのものが見出しと同じ語の文（「＊脂肪について答えよう。」）は、
    画面の見出しと重なるので入れない
  - head が null の文: 続けて並ぶ head が null の文のうち、章が同じもの。次の節の見出しになっている文
    （すぐ後の文の head がその文と同じ語。「雄の精巣について。」）は次の節に属するので入れない
  - 長いまとまりは、問の文に近い順に MAX_CONTEXT 文まで
- ○× と選択問題（tf・choice）: 解く画面には出さない。解説には、すぐ前とすぐ後の同じ head の文を 1 つずつ出す
"""

from __future__ import annotations

from common import normalize

# 問の文と合わせて 8 文（スライド 1 枚・プリントの 1 節がおさまる長さ）。これを超えるまとまりは近い順に切る
MAX_CONTEXT = 7
HEAD_MARKS = "*＊・･"


def _bare(text: str) -> str:
    """見出しと文を比べる形（頭の ＊ ・ を除く）"""
    return normalize(text).lstrip(HEAD_MARKS)


def is_heading(sents: list[dict], i: int) -> bool:
    """sents[i] が次の節の見出しか（すぐ後の文の head がこの文と同じ語）"""
    nxt = sents[i + 1] if i + 1 < len(sents) else None
    return nxt is not None and nxt["head"] is not None and _bare(nxt["head"]) == _bare(sents[i]["text"])


def unit(sents: list[dict], i: int, default_chapter: str) -> list[int]:
    """sents[i] と同じまとまりの文の位置（資料の順・自分を含む）。sents は 1 つの半面の文"""
    head = sents[i]["head"]
    if head is not None:
        return [j for j, s in enumerate(sents) if s["head"] == head and (j == i or _bare(s["text"]) != _bare(head))]

    def chapter(j: int) -> str:
        return sents[j].get("chapter") or default_chapter

    def joins(j: int) -> bool:
        return sents[j]["head"] is None and chapter(j) == chapter(i) and not is_heading(sents, j)

    lo, hi = i, i
    while lo > 0 and joins(lo - 1):
        lo -= 1
    while hi + 1 < len(sents) and joins(hi + 1):
        hi += 1
    return list(range(lo, hi + 1))


def nearest(members: list[int], i: int, limit: int = MAX_CONTEXT) -> tuple[list[int], list[int]]:
    """まとまり members から、i に近い順に limit 個を選び、（前, 後ろ）に分ける（どちらも資料の順）"""
    pos = members.index(i)
    picked = sorted((p for p in range(len(members)) if p != pos), key=lambda p: (abs(p - pos), p))[:limit]
    return [members[p] for p in sorted(picked) if p < pos], [members[p] for p in sorted(picked) if p > pos]


def neighbors(model: dict, sid: str) -> tuple[str | None, str | None]:
    """同じ半面で、見出し（head）が同じすぐ前とすぐ後の文"""
    at = model["sents"][sid]
    half, i, head = at["half"], at["i"], at["s"]["head"]
    prev = half["sents"][i - 1]["id"] if i > 0 and half["sents"][i - 1]["head"] == head else None
    nxt = half["sents"][i + 1]["id"] if i + 1 < len(half["sents"]) and half["sents"][i + 1]["head"] == head else None
    return prev, nxt


def context(model: dict, q: dict) -> tuple[list[str], list[str]]:
    """問 q の前後の文の ID（前, 後ろ）"""
    if q["kind"] != "fill":
        prev, nxt = neighbors(model, q["sent"])
        return [prev] if prev else [], [nxt] if nxt else []
    at = model["sents"][q["sent"]]
    sents = at["half"]["sents"]
    before, after = nearest(unit(sents, at["i"], at["half"]["entry"]["chapter"]), at["i"])
    return [sents[j]["id"] for j in before], [sents[j]["id"] for j in after]


def dropped(model: dict, q: dict) -> int:
    """まとまりが長く、MAX_CONTEXT 文で切ったときに出さなかった文の数（括弧の問でない・切らなかったなら 0）"""
    if q["kind"] != "fill":
        return 0
    at = model["sents"][q["sent"]]
    return max(0, len(unit(at["half"]["sents"], at["i"], at["half"]["entry"]["chapter"])) - 1 - MAX_CONTEXT)

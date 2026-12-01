"""スクリプトが共に使う表と関数（章の表・比べるための正規化・丸数字・ページの指定）。

normalize と circled は docs/core.js に同じものがある（tests/test_normalize.py が両方に同じ表を通す）。
"""

from __future__ import annotations

import re
import unicodedata

# まとめページの章立て（slug, 表示名）。この順でトップに並ぶ
CHAPTERS: list[tuple[str, str]] = [
    ("s1", "栄養と栄養素"),
    ("s2", "炭水化物"),
    ("s3", "タンパク質・アミノ酸"),
    ("s4", "脂質"),
    ("s5", "ビタミン"),
    ("s6", "フードの種類・与え方・添加物"),
    ("s7", "食性・嗜好"),
    ("s8", "エネルギーと給与量の計算"),
    ("s9", "ライフステージ"),
    ("s10", "繁殖学"),
    ("s11", "解剖生理（ヒトと犬猫の比較）"),
    ("s12", "肥満"),
    ("s13", "心疾患"),
    ("s14", "糖尿病"),
    ("s15", "消化器疾患"),
    ("s16", "皮膚疾患"),
    ("s17", "腎疾患・肝疾患"),
    ("s18", "○× 問題"),
]
CHAPTER_SLUGS = [slug for slug, _ in CHAPTERS]
CHAPTER_NAMES = dict(CHAPTERS)
PAGE_COUNT = 34
SIDE_NAMES = {"L": "左", "R": "右", "F": "全面"}

# 括弧の種類をそろえる（NFKC の後に残る全角の括弧も含める）。docs/core.js の normalize と同じ
BRACKETS = str.maketrans({c: "(" for c in "[{【「『〔〈《"} | {c: ")" for c in "]}】」』〕〉》"})
# カタカナ（ァ〜ヶ）をひらがなにする
KANA = str.maketrans({chr(c): chr(c - 0x60) for c in range(0x30A1, 0x30F7)})
WS_RE = re.compile(r"\s+")
MONTHS_RE = re.compile(r"[ヶヵケ](?=月)")
# 数字に挟まれた範囲の印。iPhone のかな入力の「ー」もここに入れる（「6ー7」と打っても「6〜7」と同じにする）
RANGE_RE = re.compile(r"(\d)[-‐‑‒–—―−ー~〜](?=\d)")
THOUSANDS_RE = re.compile(r"(\d),(?=\d{3}(?!\d))")
TAIL_RE = re.compile(r"[。.]+$")


def normalize(text: str) -> str:
    """比べるための形（data/SCHEMA.md の「判定」）。
    NFKC → 空白を除く → 小文字 → 「ヶ月」を「か月」→ カタカナをひらがな → 括弧の種類 → 数字に挟まれた範囲の印を 〜 に
    （~ ～ は場所を問わず 〜）→ 数字の 3 桁区切りを除く → 末尾の句点を除く"""
    t = WS_RE.sub("", unicodedata.normalize("NFKC", text)).lower()
    t = MONTHS_RE.sub("か", t).translate(KANA).translate(BRACKETS).replace("~", "〜")
    t = RANGE_RE.sub(r"\1〜", t)
    t = THOUSANDS_RE.sub(r"\1", t)
    return TAIL_RE.sub("", t)


def accepted_forms(blank: dict) -> set[str]:
    """空欄の答えとして認める形（normalize 済み）。答え・別表記と、unit があればそれぞれに単位を付けた形"""
    base = [blank["answer"], *(blank.get("also") or [])]
    unit = blank.get("unit")
    forms = {normalize(a) for a in base}
    if unit:
        forms |= {normalize(a + unit) for a in base}
    return forms


def circled(n: int | None) -> str:
    """丸数字（1〜50）。番号が無ければ ？"""
    if n is None:
        return "？"
    if 1 <= n <= 20:
        return chr(0x2460 + n - 1)
    if 21 <= n <= 35:
        return chr(0x3251 + n - 21)
    if 36 <= n <= 50:
        return chr(0x32B1 + n - 36)
    return f"({n})"


def where_label(page: int, side: str) -> str:
    """「PDF 7 ページ（左）」（docs/core.js の whereLabel と同じ）"""
    return f"PDF {page} ページ（{SIDE_NAMES.get(side, side)}）"


def parse_pages(text: str, count: int = PAGE_COUNT) -> list[int]:
    """「3,10-12」→ [3, 10, 11, 12]。書き方が違う・1〜count の外なら ValueError"""
    pages: set[int] = set()
    for part in text.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not m:
            raise ValueError(f"ページの書き方が違う: {part!r}（例: 3,10-12）")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        if not (1 <= lo <= hi <= count):
            raise ValueError(f"ページは 1〜{count} の範囲で指定する: {part!r}")
        pages.update(range(lo, hi + 1))
    return sorted(pages)

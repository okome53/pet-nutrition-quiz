"""データの検査で使う基本の形の確かめ（空でない文か・キーの過不足）。scripts/validate.py が使う。"""

from __future__ import annotations


def is_text(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def is_text_or_none(v) -> bool:
    return v is None or is_text(v)


def key_errors(where: str, obj, keys: set[str], optional: set[str] = frozenset()) -> list[str]:
    """keys はすべて要るキー、optional は付けてもよいキー"""
    if not isinstance(obj, dict):
        return [f"{where}: オブジェクトになっていない"]
    if not keys <= set(obj) <= keys | optional:
        missing, extra = sorted(keys - set(obj)), sorted(set(obj) - keys - optional)
        return [f"{where}: 項目の過不足（足りない {missing}・余分 {extra}）"]
    return []


def text_list_errors(where: str, label: str, v) -> list[str]:
    if not isinstance(v, list) or not all(is_text(x) for x in v):
        return [f"{where}: {label} は空でない文の配列にする"]
    return []

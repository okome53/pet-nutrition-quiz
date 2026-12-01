"""data/page_map.json と 1 ページ分のデータ（data/pages/NN.json）の検査。scripts/build.py が呼ぶ。

決まりの正は data/SCHEMA.md。見つけた問題をすべて文で返し、1 つ目で止めない。
"""

from __future__ import annotations

import re

from common import CHAPTER_SLUGS, PAGE_COUNT, normalize
from shapes import is_text, is_text_or_none, key_errors

PAGE_KEYS = {"page", "halves"}
HALF_KEYS = {"sents", "questions", "hand_skipped", "no_answer"}
MAP_KEYS = {"doc", "page", "layout", "chapter", "others"}
SENT_KEYS = {"id", "head", "src", "ink", "text", "red"}
FILL_KEYS = {"kind", "id", "sent", "blanks", "groups", "unsure"}
CHOICE_KEYS = {"kind", "id", "sent", "choices", "answer", "unsure"}
TF_KEYS = {"kind", "id", "sent", "answer", "unsure"}
BLANK_KEYS = {"k", "answer", "also", "unit", "src", "unsure"}
HAND_KEYS = {"near", "text", "why"}
NO_ANSWER_KEYS = {"sent", "why"}
LAYOUTS = ("print", "slides", "tf", "blank")
INKS = ("black", "red", "blue")
BLANK_SRCS = ("paren", "red", "hand")
MAX_BLANKS = 6          # 1 問の空欄の上限（超えるなら文の区切りで分ける）
MAX_GROUP_BLANKS = 12   # 区切りの無い列挙（空欄が全部 1 つの順不同の組）だけはここまで
MAX_CHOSEN = 3          # Claude が選んだ空欄（赤字・手書き）は 1 文 3 つまで

HALF_ID_RE = re.compile(r"(\d{2})([LRF])")
SENT_ID_RE = re.compile(r"(\d{2}[LRF])-s\d{2,3}")
QUESTION_ID_RE = re.compile(r"(\d{2}[LRF])-q\d{2,3}")
MARKER_RE = re.compile(r"\{\{b:([^{}]*)\}\}")
BLANK_REF_RE = re.compile(r"(\d{2}[LRF]-q\d{2,3})\.([1-9]\d?)")
CHOICE_KEY_RE = re.compile(r"[^\s{}]{1,3}")
CLOSERS = ")）]］】」』〕〉》 　"


# ---------------------------------------------------------------- page_map


def _check_map_entry(hid: str, v) -> list[str]:
    errors = key_errors(f"page_map {hid}", v, MAP_KEYS, {"flip"})
    if errors:
        return errors
    if v["layout"] not in LAYOUTS:
        return [f"page_map {hid}: layout は {'・'.join(LAYOUTS)} のどれか"]
    if "flip" in v and v["flip"] is not True:
        errors.append(f"page_map {hid}: flip は true だけ（逆さでなければキーごと消す）")
    if v["layout"] == "blank":
        if v["doc"] is not None or v["page"] is not None or v["chapter"] is not None or v["others"] != []:
            errors.append(f"page_map {hid}: blank の半面は doc・page・chapter が null、others が []")
        return errors
    if not is_text(v["doc"]):
        errors.append(f"page_map {hid}: doc（資料記号）が空")
    if v["page"] is not None and not (isinstance(v["page"], int) and not isinstance(v["page"], bool) and v["page"] >= 1):
        errors.append(f"page_map {hid}: page は印刷のページ番号（1 以上の整数）か null")
    if v["chapter"] not in CHAPTER_SLUGS:
        errors.append(f"page_map {hid}: chapter {v['chapter']!r} が章の表に無い")
    others = v["others"]
    if not isinstance(others, list) or not all(x in CHAPTER_SLUGS for x in others) or len(set(others)) != len(others) \
            or v["chapter"] in others:
        errors.append(f"page_map {hid}: others は chapter 以外の章の slug の重複のない配列")
    return errors


def check_page_map(raw) -> list[str]:
    """34 ページすべてに L と R（または F 1 つ）があり、各半面の形が合うこと。flip はページの 2 つの半面でそろえる"""
    if not isinstance(raw, dict):
        return ["page_map は {\"03L\": {...}} の形にする"]
    errors = []
    for hid, v in raw.items():
        m = HALF_ID_RE.fullmatch(hid)
        if not m or not 1 <= int(m.group(1)) <= PAGE_COUNT:
            errors.append(f"page_map: キー {hid!r} は 01L〜{PAGE_COUNT}R の形にする")
            continue
        errors += _check_map_entry(hid, v)
    for page in range(1, PAGE_COUNT + 1):
        sides = sorted(h[2] for h in raw if h[:2] == f"{page:02d}")
        if sides not in (["L", "R"], ["F"]):
            errors.append(f"page_map: {page} ページの半面が {sides}（L と R、または F だけ）")
        elif sides == ["L", "R"] and not errors:
            flips = {raw[f"{page:02d}{s}"].get("flip") is True for s in sides}
            if len(flips) != 1:
                errors.append(f"page_map: {page} ページの flip が左右で違う（逆さはページ単位）")
    return errors


def content_sides(page_map: dict, page: int) -> list[str]:
    """そのページの、白紙でない半面"""
    return [s for s in "LRF" if page_map.get(f"{page:02d}{s}", {}).get("layout") not in (None, "blank")]


# ---------------------------------------------------------------- 文


def filled(text: str, answers: dict[str, str]) -> str:
    """空欄の印を答えで埋めた文（赤字・via の確かめに使う）"""
    return MARKER_RE.sub(lambda m: answers.get(m.group(1), ""), text)


def _chapter_errors(where: str, x: dict, entry: dict) -> list[str]:
    if "chapter" not in x:
        return []
    allowed = [entry["chapter"], *entry["others"]]
    if x["chapter"] not in allowed:
        return [f"{where}: chapter {x['chapter']!r} は page_map のこの半面の章 {allowed} に無い（page_map の others に足す）"]
    return []


def check_sent(where: str, s, hid: str, entry: dict) -> list[str]:
    errors = key_errors(where, s, SENT_KEYS, {"chapter"})
    if errors:
        return errors
    m = SENT_ID_RE.fullmatch(s["id"]) if isinstance(s["id"], str) else None
    if not m or m.group(1) != hid:
        errors.append(f"{where}: 文の ID {s['id']!r} は {hid}-s01 の形にする")
    if not is_text_or_none(s["head"]):
        errors.append(f"{where}: head は null か空でない文")
    if s["src"] not in ("print", "hand"):
        errors.append(f"{where}: src は print か hand")
    if s["ink"] not in INKS:
        errors.append(f"{where}: ink は {'・'.join(INKS)} のどれか")
    if not is_text(s["text"]):
        return errors + [f"{where}: text が空"]
    rest = MARKER_RE.sub("", s["text"])
    if "{{" in rest or "}}" in rest:
        errors.append(f"{where}: text に {{{{b:問ID.k}}}} の形でない波括弧がある")
    red = s["red"]
    if not isinstance(red, list) or not all(is_text(x) for x in red):
        errors.append(f"{where}: red は空でない文の配列")
    elif s["ink"] == "red" and red:
        errors.append(f"{where}: 文全体が赤字（ink: red）なら red は []")
    return errors + _chapter_errors(where, s, entry)


# ---------------------------------------------------------------- 問


def _check_also(where: str, b: dict) -> list[str]:
    also = b["also"]
    if not isinstance(also, list) or not all(is_text(a) for a in also):
        return [f"{where}: also は空でない文の配列"]
    unit = b["unit"] if is_text(b["unit"]) else ""
    seen = {normalize(b["answer"]), normalize(b["answer"] + unit)}
    errors = []
    for a in also:
        if normalize(a) in seen:
            errors.append(f"{where}: 別表記「{a}」は答え・ほかの別表記と同じ形になる（カタカナ↔ひらがな・全角半角・単位は自動でそろうので登録不要）")
        seen |= {normalize(a), normalize(a + unit)}
    return errors


def _check_blank(where: str, b, k: int) -> list[str]:
    errors = key_errors(where, b, BLANK_KEYS)
    if errors:
        return errors
    if b["k"] != k:
        errors.append(f"{where}: k は 1 から順に（今 {b['k']!r}・ここは {k}）")
    if not is_text(b["answer"]):
        return errors + [f"{where}: answer が空"]
    if not is_text_or_none(b["unit"]):
        errors.append(f"{where}: unit は null か空でない文")
    if b["src"] not in BLANK_SRCS:
        errors.append(f"{where}: src は {'・'.join(BLANK_SRCS)} のどれか")
    if not is_text_or_none(b["unsure"]):
        errors.append(f"{where}: unsure は null か空でない文")
    return errors + _check_also(where, b)


def _check_groups(where: str, groups, ks: list[int]) -> list[str]:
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


def _unit_follows(text: str, ref: str, unit: str) -> bool:
    """unit が空欄のすぐ後（閉じ括弧・空白を飛ばした所）に印刷されているか"""
    at = text.find("{{b:" + ref + "}}")
    rest = text[at + len(ref) + 6:].lstrip(CLOSERS)
    return rest.startswith(unit)


def _is_hand_list(q: dict, sent: dict, whole_group: bool) -> bool:
    """印刷の語の横に書いた手書きの列挙（手書きの文・head あり・空欄が全部手書きで 1 つの順不同の組）。
    「1 文 3 つまで」の例外（data/SCHEMA.md 3.）。head が無ければ例外にしない"""
    return (sent.get("src") == "hand" and is_text(sent.get("head")) and whole_group
            and all(b["src"] == "hand" for b in q["blanks"]))


def check_fill(where: str, q: dict, sent: dict) -> list[str]:
    blanks = q["blanks"]
    if not isinstance(blanks, list) or not blanks:
        return [f"{where}: blanks が空"]
    errors = []
    for i, b in enumerate(blanks, 1):
        errors += _check_blank(f"{where} の空欄 {i}", b, i)
    if errors:
        return errors
    ks = [b["k"] for b in blanks]
    errors += _check_groups(where, q["groups"], ks)
    whole_group = isinstance(q["groups"], list) and len(q["groups"]) == 1 and sorted(q["groups"][0]) == ks
    limit = MAX_GROUP_BLANKS if whole_group else MAX_BLANKS
    if len(blanks) > limit:
        errors.append(f"{where}: 空欄が {len(blanks)} 個（{limit} 個まで。文の区切りで分ける）")
    chosen = [b for b in blanks if b["src"] in ("red", "hand")]
    if len(chosen) > MAX_CHOSEN and not _is_hand_list(q, sent, whole_group):
        errors.append(f"{where}: 赤字・手書きから選んだ空欄が {len(chosen)} 個（1 文 {MAX_CHOSEN} つまで。"
                      "印刷の語の横の手書きの列挙だけは、文の head にその語を書き、空欄を全部 1 つの順不同の組にすれば例外）")
    want = [f"{q['id']}.{k}" for k in ks]
    if is_text(sent.get("text")) and MARKER_RE.findall(sent["text"]) != want:
        errors.append(f"{where}: 文 {sent['id']} の空欄の印 {MARKER_RE.findall(sent['text'])} が {want} と合わない（順も含めて）")
        return errors
    reds = [normalize(r) for r in sent.get("red") or [] if is_text(r)]
    for b in blanks:
        ref = f"{q['id']}.{b['k']}"
        if b["unit"] and not _unit_follows(sent["text"], ref, b["unit"]):
            errors.append(f"{where}: 空欄 {b['k']} の unit「{b['unit']}」が空欄のすぐ後に印刷されていない")
        if b["src"] == "red" and sent.get("ink") != "red" and not any(normalize(b["answer"]) in r for r in reds):
            errors.append(f"{where}: 空欄 {b['k']} は赤字から選んだのに、答え「{b['answer']}」が文の red に無い")
    return errors


def check_choice(where: str, q: dict) -> list[str]:
    choices = q["choices"]
    if not isinstance(choices, list) or len(choices) < 2:
        return [f"{where}: choices は 2 つ以上"]
    errors, keys = [], []
    for i, c in enumerate(choices, 1):
        errs = key_errors(f"{where} の選択肢 {i}", c, {"k", "t"})
        if errs:
            errors += errs
            continue
        if not (isinstance(c["k"], str) and CHOICE_KEY_RE.fullmatch(c["k"])):
            errors.append(f"{where}: 選択肢 {i} の記号 {c['k']!r} は空白を含まない 1〜3 文字")
        if not is_text(c["t"]):
            errors.append(f"{where}: 選択肢 {i} の文が空")
        keys.append(c["k"])
    if len(set(keys)) != len(keys):
        errors.append(f"{where}: 選択肢の記号が重複している {keys}")
    if q["answer"] not in keys:
        errors.append(f"{where}: answer {q['answer']!r} が選択肢の記号 {keys} に無い")
    return errors


def check_question(where: str, q, hid: str, sents: dict[str, dict], entry: dict) -> list[str]:
    kind = q.get("kind") if isinstance(q, dict) else None
    keys = {"fill": FILL_KEYS, "choice": CHOICE_KEYS, "tf": TF_KEYS}.get(kind)
    if keys is None:
        return [f"{where}: kind は fill・choice・tf のどれか（今 {kind!r}）"]
    errors = key_errors(where, q, keys, {"chapter"})
    if errors:
        return errors
    m = QUESTION_ID_RE.fullmatch(q["id"]) if isinstance(q["id"], str) else None
    if not m or m.group(1) != hid:
        return [f"{where}: 問の ID {q['id']!r} は {hid}-q01 の形にする"]
    where = f"{where}（{q['id']}）"
    sent = sents.get(q["sent"]) if isinstance(q["sent"], str) else None
    if sent is None:
        return [f"{where}: sent {q['sent']!r} がこの半面の文に無い"]
    if not is_text_or_none(q["unsure"]):
        errors.append(f"{where}: unsure は null か空でない文")
    errors += _chapter_errors(where, q, entry)
    if kind == "fill":
        return errors + check_fill(where, q, sent)
    if is_text(sent.get("text")) and MARKER_RE.search(sent["text"]):
        errors.append(f"{where}: {kind} の問の文に空欄の印がある（空欄は fill の問だけ）")
    if kind == "tf":
        return errors + ([] if isinstance(q["answer"], bool) else [f"{where}: ○× の answer は true か false"])
    return errors + check_choice(where, q)


# ---------------------------------------------------------------- 半面とページ


def _check_notes(where: str, half: dict, sent_ids: set[str]) -> list[str]:
    errors = []
    for label, keys, ref in (("hand_skipped", HAND_KEYS, "near"), ("no_answer", NO_ANSWER_KEYS, "sent")):
        items = half[label]
        if not isinstance(items, list):
            errors.append(f"{where}: {label} は配列")
            continue
        for i, x in enumerate(items, 1):
            errs = key_errors(f"{where} の {label} {i}", x, keys)
            if errs:
                errors += errs
                continue
            if not all(is_text(x[k]) for k in keys - {ref}):
                errors.append(f"{where}: {label} {i} の文が空")
            if not (x[ref] in sent_ids or (ref == "near" and x[ref] is None)):
                errors.append(f"{where}: {label} {i} の {ref} {x[ref]!r} がこの半面の文に無い")
    return errors


def _cross_errors(where: str, sents: list[dict], questions: list[dict], skipped: list[dict]) -> list[str]:
    """文と問の対応: 1 つの文を指す問は 1 つまで。文の中の空欄の印は、その文を指す fill の問のもの。
    手書き・赤字を含む文（src: hand・ink: red・red が空でない）は、問にするか hand_skipped の near で指す"""
    errors = []
    owner: dict[str, str] = {}
    for q in questions:
        if q["sent"] in owner:
            errors.append(f"{where}: 文 {q['sent']} を {owner[q['sent']]} と {q['id']} の 2 つの問が指している（1 問 = 1 文）")
        owner[q["sent"]] = q["id"]
    noted = {x["near"] for x in skipped}
    for s in sents:
        if (s["src"] == "hand" or s["ink"] == "red" or s["red"]) and s["id"] not in owner and s["id"] not in noted:
            errors.append(f"{where}: 文 {s['id']} は手書き・赤字なのに、問にも hand_skipped にもなっていない"
                          f"（問にするか、hand_skipped に near: {s['id']} と理由を書く）")
        for ref in MARKER_RE.findall(s["text"]):
            m = BLANK_REF_RE.fullmatch(ref)
            if not m:
                errors.append(f"{where}: 文 {s['id']} の空欄の印 {ref!r} は 問ID.k の形にする")
            elif owner.get(s["id"]) != m.group(1):
                errors.append(f"{where}: 文 {s['id']} の空欄の印 {ref} は、この文を指す問のものでない")
    return errors


def _red_errors(where: str, sents: list[dict], questions: list[dict]) -> list[str]:
    answers = {f"{q['id']}.{b['k']}": b["answer"] for q in questions if q["kind"] == "fill" for b in q["blanks"]}
    errors = []
    for s in sents:
        text = normalize(filled(s["text"], answers))
        for r in s["red"]:
            if normalize(r) not in text:
                errors.append(f"{where}: 文 {s['id']} の赤字「{r}」が文（空欄を答えで埋めた形）の中に無い")
    return errors


def check_half(where: str, hid: str, half, entry: dict) -> list[str]:
    errors = key_errors(where, half, HALF_KEYS)
    if errors:
        return errors
    if not isinstance(half["sents"], list) or not half["sents"] or not isinstance(half["questions"], list):
        return [f"{where}: sents は 1 つ以上の文の配列、questions は配列"]
    for i, s in enumerate(half["sents"], 1):
        errors += check_sent(f"{where} の文 {i}", s, hid, entry)
    if errors:
        return errors
    sents = {s["id"]: s for s in half["sents"]}
    if len(sents) != len(half["sents"]):
        errors.append(f"{where}: 文の ID が重複している")
    for i, q in enumerate(half["questions"], 1):
        errors += check_question(f"{where} の問 {i}", q, hid, sents, entry)
    errors += _check_notes(where, half, set(sents))
    if errors:
        return errors
    ids = [q["id"] for q in half["questions"]]
    if len(set(ids)) != len(ids):
        errors.append(f"{where}: 問の ID が重複している")
    return (errors + _cross_errors(where, half["sents"], half["questions"], half["hand_skipped"])
            + _red_errors(where, half["sents"], half["questions"]))


def check_page(name: str, data, page_map: dict) -> list[str]:
    """1 ページ（data/pages/NN.json）を検査する。白紙でない半面がちょうどそろっていること"""
    errors = key_errors(name, data, PAGE_KEYS)
    if errors:
        return errors
    page = data["page"]
    if not (isinstance(page, int) and not isinstance(page, bool) and 1 <= page <= PAGE_COUNT):
        return [f"{name}: page は 1〜{PAGE_COUNT} の整数"]
    if name != f"{page:02d}.json":
        errors.append(f"{name}: ファイル名と page {page} が合わない（{page:02d}.json にする）")
    halves = data["halves"]
    want = content_sides(page_map, page)
    if not isinstance(halves, dict) or sorted(halves) != sorted(want):
        got = sorted(halves) if isinstance(halves, dict) else halves
        return errors + [f"{name}: halves の半面 {got} が page_map の白紙でない半面 {want} と違う"]
    for side in want:
        hid = f"{page:02d}{side}"
        errors += check_half(f"{name} の {side}", hid, halves[side], page_map[hid])
    return errors

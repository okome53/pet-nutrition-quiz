"""本人に原本で確かめてもらう一覧（data/review.md）を組み立てる。scripts/build.py が呼ぶ。

並びは章（問の主の章）→ ページ → 左右 → 文の順。どの行にもチェック欄を付ける。
"""

from __future__ import annotations

from common import CHAPTER_NAMES, CHAPTER_SLUGS, circled, where_label
from validate import MARKER_RE

SRC_NAMES = {"red": "赤字", "hand": "手書き"}
SRC_ALL = {"paren": "答えの欄", **SRC_NAMES}


def sent_text(s: dict, answers: dict[str, str], target: str | None = None) -> str:
    """空欄を答えで埋めた文。target の空欄は ［ ］ で囲む"""
    def put(m) -> str:
        a = answers.get(m.group(1), "？")
        return f"［{a}］" if m.group(1) == target else a
    return MARKER_RE.sub(put, s["text"]).replace("\n", " ")


def _place(half: dict, chapter: str) -> str:
    return f"{where_label(half['page'], half['side'])}・{CHAPTER_NAMES.get(chapter, chapter)}"


def _key(chapter: str, half: dict, pos: int) -> tuple:
    return (CHAPTER_SLUGS.index(chapter), half["page"], "LRF".index(half["side"]), pos)


def _answer_text(q: dict) -> str:
    if q["kind"] == "tf":
        return "○" if q["answer"] else "×"
    if q["kind"] == "choice":
        t = next(c["t"] for c in q["choices"] if c["k"] == q["answer"])
        return f"{q['answer']} {t}"
    extra = "・".join(x["answer"] for x in q.get("extra", []))
    return "・".join(f"{circled(b['k'])}{b['answer']}" for b in q["blanks"]) + (f"（組の追加の正解: {extra}）" if extra else "")


def _extra_lines(q: dict, s: dict, answers: dict[str, str], place: str) -> tuple[list[str], list[str]]:
    """組の追加の正解の行（要確認, 一覧）"""
    unsure, listed = [], []
    for x in q.get("extra", []):
        ks = "".join(circled(k) for k in q["groups"][x["group"] - 1])
        head = f"- [ ] `{q['id']}` {ks} の追加の正解（{SRC_ALL[x['src']]}）「{x['answer']}」（{place}）"
        listed.append(f"{head}\n  - 文: {sent_text(s, answers)}")
        if x["unsure"]:
            unsure.append(f"{head}\n  - 理由: {x['unsure']}\n  - 文: {sent_text(s, answers)}")
    return unsure, listed


def question_entries(model: dict, rows: dict) -> dict[str, list[tuple[tuple, str]]]:
    """問ごとの行（要確認・Claude が選んだ空欄・関連文）"""
    answers = model["answers"]
    out: dict[str, list] = {"unsure": [], "chosen": [], "extra": [], "related": []}
    for rec in model["questions"]:
        q, h, s = rec["q"], rec["half"], rec["sent"]
        key, place = _key(rec["primary"], h, h["sents"].index(s)), _place(h, rec["primary"])
        if q["unsure"]:
            out["unsure"].append((key, f"- [ ] `{q['id']}`「{_answer_text(q)}」（{place}）\n  - 理由: {q['unsure']}\n"
                                       f"  - 文: {sent_text(s, answers)}"))
        for b in q.get("blanks", []):
            ref = f"{q['id']}.{b['k']}"
            if b["unsure"]:
                out["unsure"].append((key, f"- [ ] `{q['id']}` {circled(b['k'])}「{b['answer']}」（{place}）\n"
                                           f"  - 理由: {b['unsure']}\n  - 文: {sent_text(s, answers, ref)}"))
            if b["src"] in SRC_NAMES:
                out["chosen"].append((key, f"- [ ] `{q['id']}` {circled(b['k'])}（{SRC_NAMES[b['src']]}）「{b['answer']}」"
                                           f"（{place}）\n  - 文: {sent_text(s, answers, ref)}"))
        unsure, listed = _extra_lines(q, s, answers, place)
        out["unsure"] += [(key, line) for line in unsure]
        out["extra"] += [(key, line) for line in listed]
        out["related"].append((key, _related_line(model, rec, rows, place)))
    return out


def _related_line(model: dict, rec: dict, rows: dict, place: str) -> str:
    q = rec["q"]
    head = f"- [ ] `{q['id']}`（{place}）"
    if q["id"] not in rows:
        return f"{head} → まだ行が無い"
    row = rows[q["id"]]
    if row is None:
        return f"{head} → 関連文なし"
    at = model["sents"][row["sent"]]
    return (f"{head} → `{row['sent']}`（{where_label(at['half']['page'], at['half']['side'])}・via「{row['via']}」）\n"
            f"  - 問の文: {sent_text(rec['sent'], model['answers'])}\n"
            f"  - 関連文: {sent_text(at['s'], model['answers'])}")


def note_entries(model: dict) -> dict[str, list[tuple[tuple, str]]]:
    """半面ごとの行（問にしなかった手書き・答えの無い括弧）。章は近くの文の章か半面の既定"""
    answers = model["answers"]
    out: dict[str, list] = {"hand": [], "no_answer": []}
    for h in model["halves"]:
        sents = {s["id"]: s for s in h["sents"]}
        for label, ref_key, items in (("hand", "near", h["hand_skipped"]), ("no_answer", "sent", h["no_answer"])):
            for i, x in enumerate(items):
                s = sents.get(x[ref_key])
                chapter = (s or {}).get("chapter") or h["entry"]["chapter"]
                key = _key(chapter, h, h["sents"].index(s) if s else len(h["sents"]) + i)
                near = f"\n  - 文: {sent_text(s, answers)}" if s else ""
                body = f"「{x['text']}」" if label == "hand" else f"`{x['sent']}`"
                out[label].append((key, f"- [ ] {body}（{_place(h, chapter)}）\n  - 理由: {x['why']}{near}"))
    return out


def render_review(model: dict, rows: dict) -> tuple[str, str]:
    """（review.md の中身, 件数の要約）"""
    parts = question_entries(model, rows) | note_entries(model)
    lines = {k: [line for _, line in sorted(v, key=lambda e: e[0])] for k, v in parts.items()}
    pages = sorted({h["page"] for h in model["halves"]})
    counts = (f"要確認 {len(lines['unsure'])}・選んだ空欄 {len(lines['chosen'])}・組の追加の正解 {len(lines['extra'])}・"
              f"問にしなかった手書き {len(lines['hand'])}・答えの無い括弧 {len(lines['no_answer'])}")
    text = ["# 確かめてほしい一覧（原本と照らし合わせる）", "",
            "`python3 scripts/build.py` が `data/pages/*.json` と `data/related/*.json` から書き出す。"
            "**このファイルは手で直さない**（直すのは `data/pages/*.json` と `data/related/*.json`）。", "",
            "原本で確かめた返事を受けてデータを直し、`unsure` を `null` に戻すと「要確認」から消える。並びは章とページの順。", "",
            f"- 対象のページ: {len(pages)} ページ（{'・'.join(map(str, pages)) or 'なし'}）",
            f"- {counts}", "",
            "## 要確認（読みに自信がない答え）", "", *(lines["unsure"] or ["なし"]), "",
            "## Claude が選んだ空欄（赤字・括弧の外の手書きから）", "",
            "空欄にした語が問として適切か、ほかの語の方がよいかを見る。", "", *(lines["chosen"] or ["なし"]), "",
            "## 組の追加の正解（順不同の組の欄の数より多い正解の候補）", "",
            "欄の答えのほかに、この語を書いても ○ になる。資料に書かれた語か・読みが合っているかを見る。", "",
            *(lines["extra"] or ["なし"]), "",
            "## 問にしなかった手書き", "", *(lines["hand"] or ["なし"]), "",
            "## 答えの無い括弧", "", *(lines["no_answer"] or ["なし"]), "",
            "## 関連文（解説の補足）の対応", "",
            "問の文と関連文に同じ語（via）が入っていることは build が確かめている。内容が補足として合っているかを見る。", "",
            *(lines["related"] or ["なし"])]
    return "\n".join(text) + "\n", counts

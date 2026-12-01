"""公開物（docs/）の形と禁止事項、リポジトリに入れてはいけないファイルが無いこと、画面の流れを確かめる。

画面の流れは tests/fixtures/dom_stub.js（DOM の最小の代わり）の上で、見本を build した questions.js を使って動かす。
見た目と iPhone での入力・変換の確定は、手元で python3 -m http.server -d docs を開いて確かめる。
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import DOCS, REPO_ROOT, run_screen

INDEX_PATH = DOCS / "index.html"
CSS_PATH = DOCS / "app.css"
# index.html が読む順（同じ大域で動くので、この順に連結して宣言がぶつからないことも確かめる）
SCRIPTS = ["questions.js", "core.js", "exam.js", "app.js"]
APP_SCRIPTS = [DOCS / name for name in SCRIPTS if name != "questions.js"]
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
# 文字を HTML として解釈させる書き方・文字列をコードとして動かす書き方・ブラウザの確認ダイアログ
UNSAFE_WORDS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                "setTimeout('", 'setTimeout("', "confirm(", "alert(", "prompt(")
# 画像・PDF。git に入れてよいのは docs/favicon.svg だけ
MEDIA_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".svg"}
ALLOWED_MEDIA = {"docs/favicon.svg"}
IGNORED_DIRS = {".git", ".claude", "__pycache__", ".pytest_cache", "node_modules", "work", "source"}
MIN_INPUT_PX = 16   # iPhone の Safari は 16px 未満の入力欄に触れると画面を拡大する


def code() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in APP_SCRIPTS)


def _node() -> str:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node が無いので JS の確かめを飛ばす")
    return node


# ---------------------------------------------------------------- JS の形と禁止事項


@pytest.mark.parametrize("path", [DOCS / name for name in SCRIPTS], ids=lambda p: p.name)
def test_js_parses(path: Path) -> None:
    result = subprocess.run([_node(), "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_scripts_share_the_page_without_name_clashes(tmp_path: Path) -> None:
    joined = tmp_path / "joined.js"
    joined.write_text("\n".join((DOCS / name).read_text(encoding="utf-8") for name in SCRIPTS), encoding="utf-8")
    result = subprocess.run([_node(), "--check", str(joined)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", APP_SCRIPTS, ids=lambda p: p.name)
def test_no_html_injection_dynamic_code_or_dialogs(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert [w for w in UNSAFE_WORDS if w in text] == []
    assert "console.log" not in text


@pytest.mark.parametrize("path", APP_SCRIPTS, ids=lambda p: p.name)
def test_no_network(path: Path) -> None:
    """記録はブラウザの中だけ。サーバーへ何も送らない"""
    assert re.search(r"\b(?:fetch|XMLHttpRequest|sendBeacon|WebSocket|EventSource)\b", path.read_text(encoding="utf-8")) is None


def test_storage_keys_are_namespaced() -> None:
    text = code()
    for key in ("pet-nutrition-quiz:v1:settings", "pet-nutrition-quiz:v1:records", "pet-nutrition-quiz:v1:records-bad"):
        assert f"'{key}'" in text
    keys = re.findall(r"""'([a-z-]+:[^' ]*)'""", text)
    assert keys and all(k.startswith("pet-nutrition-quiz:") for k in keys)


def test_answer_inputs_do_not_autocorrect() -> None:
    text = (DOCS / "exam.js").read_text(encoding="utf-8")
    for attr in ("['autocapitalize', 'off']", "['autocorrect', 'off']", "['autocomplete', 'off']", "['spellcheck', 'false']",
                 "'enterkeyhint'"):
        assert attr in text


# ---------------------------------------------------------------- index.html と CSS


def test_index_html_head() -> None:
    html = INDEX_PATH.read_text(encoding="utf-8")
    assert '<html lang="ja">' in html
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert '<meta name="referrer" content="no-referrer">' in html
    assert '<meta name="color-scheme" content="light">' in html
    assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in html
    assert 'content="width=device-width, initial-scale=1, viewport-fit=cover"' in html


def test_index_html_has_no_inline_code_or_outside_paths() -> None:
    html = INDEX_PATH.read_text(encoding="utf-8")
    assert re.findall(r"<script\b[^>]*>", html) == [f'<script src="{name}">' for name in SCRIPTS]
    assert "style=" not in html and "<style" not in html
    assert re.search(r"""\son[a-z]+\s*=""", html) is None   # onclick= などのインラインの処理
    assert re.findall(r"""(?:src|href)="(?:/|https?:)""", html) == []   # 外のサイト・サイトの最上位を指さない


def test_ids_used_by_scripts_exist() -> None:
    """byId('…') で探す id は index.html にあるか、JS が自分で付けるもの（採点の確認・採点の見出し）"""
    html = INDEX_PATH.read_text(encoding="utf-8")
    text = code()
    ids = re.findall(r"""\bid="([^"]+)\"""", html)
    assert len(ids) == len(set(ids)), "index.html の id が重複している"
    used = set(re.findall(r"""byId\(\s*'([^']+)'\s*\)""", text))
    used |= set(re.findall(r"""SCREENS = \[([^\]]*)\]""", text)[0].replace("'", "").replace(" ", "").split(","))
    made = set(re.findall(r"""\.id = '([^']+)'""", text))
    assert used and sorted(used - set(ids) - made) == []
    names = {n for n in re.findall(r"""input\[name="([^"]+)"\]""", text) if "${" not in n}
    names |= set(re.findall(r"""checked\('([a-z]+)'\)""", text))   # readSettings が組み立てる選択子
    assert names == {"filter", "size", "chapter"}
    assert all(f'name="{n}"' in html for n in names - {"chapter"}) and "input.name = 'chapter'" in text


def test_light_colors_only() -> None:
    """暗い配色の切り替えを置かない（ダークモードの端末でも白い背景）"""
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "prefers-color-scheme" not in css and "dark" not in css
    assert "color-scheme: light" in css


def _css_rules(css: str) -> list[tuple[str, str]]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def _px(value: str) -> float:
    m = re.fullmatch(r"\s*([\d.]+)(px|rem)\s*", value)
    assert m, f"font-size を px か rem で書く: {value!r}"
    return float(m.group(1)) * (16 if m.group(2) == "rem" else 1)


def test_inputs_are_16px_or_larger() -> None:
    rules = _css_rules(CSS_PATH.read_text(encoding="utf-8"))
    sizes = {sel: _px(m.group(1)) for sel, body in rules for m in [re.search(r"font-size:\s*([^;]+)", body)]
             if m and re.search(r"\b(?:input|textarea|select)\b", sel)}
    assert "input.answer" in sizes
    assert {sel: px for sel, px in sizes.items() if px < MIN_INPUT_PX} == {}


def test_static_files() -> None:
    assert (DOCS / ".nojekyll").exists()
    assert not (DOCS / "robots.txt").exists() and not (REPO_ROOT / "robots.txt").exists()
    html = INDEX_PATH.read_text(encoding="utf-8")
    assert '<link rel="icon" href="favicon.svg" type="image/svg+xml">' in html
    svg = (DOCS / "favicon.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "<script" not in svg and "href" not in svg


# ---------------------------------------------------------------- リポジトリに入れないもの


def test_gitignore_keeps_source_and_page_images_out() -> None:
    lines = set((REPO_ROOT / ".gitignore").read_text(encoding="utf-8").split())
    assert {"source/", "work/", ".claude/", "__pycache__/", ".pytest_cache/", ".DS_Store"} <= lines


def misplaced(files: list[str]) -> list[str]:
    """リポジトリに入れてはいけないもの: work/・source/ の中のすべてと、favicon.svg 以外の画像・PDF"""
    return [f for f in files if f.startswith(("work/", "source/"))
            or (Path(f).suffix.lower() in MEDIA_SUFFIXES and f not in ALLOWED_MEDIA)]


def test_misplaced_finds_pdf_and_page_images() -> None:
    files = ["docs/favicon.svg", "docs/index.html", "work/halves/p03-L.png", "source/nutrition.pdf", "docs/p.JPG",
             "data/page.png", "data/review.md", "img/logo.svg"]
    assert misplaced(files) == ["work/halves/p03-L.png", "source/nutrition.pdf", "docs/p.JPG", "data/page.png", "img/logo.svg"]


def test_tracked_files_have_no_pdf_or_images() -> None:
    """git に入れたものに PDF・画像・source/・work/ が無い（.gitignore の漏れや git add -f も拾う）"""
    git = shutil.which("git")
    if git is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("git の作業フォルダではない")
    result = subprocess.run([git, "-C", str(REPO_ROOT), "ls-files", "-z"], capture_output=True, text=True, check=True)
    assert misplaced([f for f in result.stdout.split("\0") if f]) == []


def test_no_media_outside_ignored_dirs() -> None:
    """まだ git に入れていないファイルも含めて、画像・PDF は work/・source/ の中だけ（favicon.svg を除く）"""
    found = []
    for path in REPO_ROOT.rglob("*"):
        rel = path.relative_to(REPO_ROOT)
        if set(rel.parts) & IGNORED_DIRS or not path.is_file():
            continue
        found += misplaced([rel.as_posix()])
    assert found == []


# ---------------------------------------------------------------- 画面の流れ（DOM の代わりの上で）


EMPTY_DATA = "const CHAPTERS = []; const CHAPTER_STATUS = {}; const SENTS = {}; const ANSWERS = {}; const QUESTIONS = [];"
TOP_STATE = """console.log(JSON.stringify({
  fatal: byId('fatal').textContent, top: !byId('screen-top').hidden,
  empty: !byId('empty-note').hidden, form: !byId('settings-form').hidden, records: !byId('records').hidden,
}));"""


def test_empty_data_shows_the_empty_note(tmp_path: Path) -> None:
    """出せる問がまだ 1 つも無いときは、止まらずに「まだ問題がありません」を出す"""
    got = run_screen(tmp_path, EMPTY_DATA, TOP_STATE)
    assert got == {"fatal": "", "top": True, "empty": True, "form": False, "records": False}


@pytest.mark.parametrize("data_js", ["", EMPTY_DATA.replace("const CHAPTER_STATUS = {}; ", "")],
                         ids=["no-data", "no-chapter-status"])
def test_missing_data_shows_fatal(tmp_path: Path, data_js: str) -> None:
    got = run_screen(tmp_path, data_js, TOP_STATE)
    assert got["fatal"].startswith("問題データを読み込めませんでした") and not got["top"]


CHAPTER_TOOLS = """
const chapters = () => document.querySelectorAll('input[name="chapter"]');
const label = slug => chapters().find(c => c.value === slug).parent.textContent;
const tool = text => buttonOf(byId('chapter-field'), text);
const badges = document.querySelectorAll('span.chapter-badge').map(b => b.textContent);
click(tool('すべて外す'));
const none = chapters().filter(c => c.checked).length;
byId('settings-form').ev.submit({ preventDefault() {} });
const err = byId('start-error').textContent, started = !byId('screen-test').hidden;
click(tool('すべて選ぶ'));
console.log(JSON.stringify({ s1: label('s1'), s6: label('s6'), badges, none, err, started,
  errAfter: byId('start-error').textContent, all: chapters().filter(c => c.checked).length, total: chapters().length }));
"""


def test_partial_chapter_label_and_select_all(tmp_path: Path, sample_build: dict) -> None:
    """転記中の章（見本の s1）の行に「転記中」を出し、正答率は今ある問で数える。章は「すべて選ぶ／すべて外す」でまとめて付け外しできる"""
    data_js = sample_build["paths"]["js"].read_text(encoding="utf-8")
    got = run_screen(tmp_path, data_js, CHAPTER_TOOLS)
    assert got["s1"] == "栄養と栄養素転記中正答率 —・解いた数 0 / 1"
    assert "転記中" not in got["s6"] and got["badges"] == ["転記中"]
    assert got["none"] == 0 and got["err"] == "章を 1 つ以上選んでください。" and got["started"] is False
    assert got["errAfter"] == "" and got["all"] == got["total"] == 5


FLOW = """
const bad = JSON.parse(saved['pet-nutrition-quiz:v1:records-bad']);
const rec = id => JSON.parse(saved['pet-nutrition-quiz:v1:records'])[id];
const scr = () => byId('screen-test');
const chapters = () => document.querySelectorAll('input[name="chapter"]');
/* 章は s6 だけを選んで始める（見本の s6 は 5 問なので、10 問を選んでも 5 問） */
chapters().forEach(c => { c.checked = c.value === 's6'; });
byId('settings-form').ev.submit({ preventDefault() {} });
const t = app.test, at = id => t.ids.indexOf(id);
/* 入れたあとも同じ入力欄の要素が画面に残っているか（描き直すと変換中の字が消える） */
const fill = (id, values) => {
  moveTest(at(id), false);
  const before = scr().querySelectorAll('input.answer');
  before.forEach((inp, k) => type(inp, values[k]));
  const after = scr().querySelectorAll('input.answer');
  return after.length === before.length && after.every((inp, k) => inp === before[k]);
};
const kept = [fill('03L-q01', ['１０％']), fill('03L-q04', ['定時', '1-2']), fill('03L-q05', ['ジユウサイショク'])];
const head = scr().querySelector('p.sent-head').textContent;   // 解答の画面に文の見出し（head）が出る
/* 括弧の問の解く画面には前後の文（同じ見出しの文・ほかの問の空欄は答えで埋める）が出る。選択問題には出さない */
const texts = (root, sel) => root.querySelectorAll(sel).map(p => p.textContent);
moveTest(at('03L-q01'), false);
const solveCtx = [texts(scr(), 'p.is-ctx'), texts(scr(), 'p.is-own'), scr().querySelector('div.passage').className];
moveTest(at('03L-q06'), false);
const choiceCtx = texts(scr(), 'p.is-ctx');
/* 日本語変換の確定の Enter では問を進めない（変換中でない Enter なら次の問へ進む） */
const fi = t.ids.findIndex((id, i) => i < t.ids.length - 1 && app.qById.get(id).kind === 'fill');
moveTest(fi, false);
const qno = () => scr().querySelector('h2.q-no').textContent;
const enter = isComposing => {
  const inputs = scr().querySelectorAll('input.answer'), last = inputs[inputs.length - 1];
  last.ev.keydown({ key: 'Enter', isComposing, preventDefault() {}, target: last });
  return qno();
};
const enters = [qno(), enter(true), enter(false)];
/* 問を出した直後の押下は受け付けない（前の画面の二度押し） */
tick = 100; moveTest(at('03L-q06'), false); click(scr().querySelectorAll('.pick')[1]); tick = 1000;
const guarded = t.answers[at('03L-q06')];
click(scr().querySelectorAll('.pick')[0]);
const picked = scr().querySelector('.pick.is-selected').textContent;
const progress = scr().querySelector('.progress').textContent;
/* 未入力が 1 問あるので、採点の前に画面の中で確かめる */
click(buttonOf(scr(), '採点する'));
const confirmText = byId('grade-confirm-text').textContent, gradedEarly = t.graded;
click(buttonOf(scr(), 'このまま採点'));
const item = id => byId(`score-item-${at(id)}`);
const head1 = byId('score-head').textContent, graded = rec('03L-q04');
const explCtx = [texts(item('03L-q01'), 'p.is-ctx'), texts(item('03L-q06'), 'p.is-ctx')];   // 解説の前後の文
const emptyButtons = item('03L-q02').querySelectorAll('button').length;
const okButtons = item('03L-q04').querySelectorAll('button').map(b => b.textContent);
click(buttonOf(item('03L-q04'), '合っていた'));
const head2 = byId('score-head').textContent, accepted = rec('03L-q04');
click(buttonOf(item('03L-q04'), '取り消す'));
const head3 = byId('score-head').textContent, undone = rec('03L-q04');
click(buttonOf(byId('screen-score'), 'トップへ戻る'));
const stat = chapters().find(c => c.value === 's6').parent.textContent;
const summary = byId('records-summary').textContent;
/* テストの途中でトップへ戻るのは 2 段階 */
byId('settings-form').ev.submit({ preventDefault() {} });
fill('03L-q02', ['ほぞん']);
byId('to-top').ev.click();
const leave1 = [byId('to-top').textContent, byId('leave-note').textContent, byId('screen-test').hidden];
byId('to-top').ev.click();
const leave2 = [app.test === null, byId('screen-top').hidden];
console.log(JSON.stringify({ bad, n: t.ids.length, kept, head, solveCtx, choiceCtx, explCtx, fi, enters, guarded, picked, progress, confirmText,
  gradedEarly, head1, graded, emptyButtons, okButtons, head2, accepted, head3, undone, stat, summary, leave1, leave2 }));
"""
BROKEN_RECORDS = ("saved['pet-nutrition-quiz:v1:records'] = JSON.stringify("
                  "{ '01L-q01': { n: 2, ok: 1, last: false, at: 5 }, '03L-q01': { n: 'x' } });")


def test_answer_grade_accept_undo_and_records(tmp_path: Path, sample_build: dict) -> None:
    """見本（s6 の 5 問）を解いて、入力で描き直さないこと・変換の確定の Enter・未入力の確かめ・採点・「合っていた」と取り消し・
    記録・章の正答率・途中で戻る を一通り動かす"""
    data_js = sample_build["paths"]["js"].read_text(encoding="utf-8")
    got = run_screen(tmp_path, data_js, FLOW, BROKEN_RECORDS)
    assert got["bad"] == [{"id": "03L-q01", "value": {"n": "x"}}]          # 形の違う記録は退避して、消さない
    assert got["n"] == 5 and got["guarded"] is None
    assert got["kept"] == [True, True, True]                                 # 入力しても描き直さない
    assert got["head"] == "＊フードの与え方"                                 # 03L-q05 の文の head が解答の画面に出る
    ctx = ["利点：比較的安価で、（保存）がきく。", "欠点：ウェットフードよりも嗜好性が低い。"]
    solve = ["利点：比較的安価で、（＿＿＿）がきく。", ctx[1]]   # 「保存」は同じテストの問（03L-q02）の答えなので伏せる
    assert got["solveCtx"] == [solve, ["水分が（①）%以下"], "sentence passage has-ctx"]   # 同じ見出しの文
    assert got["choiceCtx"] == []                                            # 選択問題の解く画面には出さない
    assert got["explCtx"] == [ctx, ["添加物の役割：美しく、（　）する。"]]   # 解説は解く画面と同じ範囲（選択問題はすぐ後の 1 文）
    fi = got["fi"]
    assert got["enters"] == [f"問 {fi + 1}", f"問 {fi + 1}", f"問 {fi + 2}"]  # 変換の確定の Enter では進まない
    assert got["picked"] == "A　ヒト（選んだ答え）" and got["progress"].endswith(" / 5（答えた問 4 / 5）")
    assert got["confirmText"].startswith("未入力が 1 問あります。") and got["gradedEarly"] is False
    assert got["head1"] == "5 問中 3 問正解"                               # 全角・カタカナ・1-2 は ○、未入力と「定時」は ×
    assert {k: got["graded"][k] for k in ("n", "ok", "last")} == {"n": 1, "ok": 0, "last": False}
    assert got["emptyButtons"] == 0 and got["okButtons"] == ["合っていた"]   # 未入力の欄には「合っていた」を出さない
    assert got["head2"] == "5 問中 4 問正解"
    assert got["accepted"] == {**got["graded"], "ok": 1, "last": True}       # 解いた回数は増やさない
    assert got["head3"] == "5 問中 3 問正解" and got["undone"] == got["graded"]
    assert got["stat"].endswith("正答率 60%・解いた数 5 / 5")
    assert got["summary"] == "解いた問 6 / 9・最後の答えが ○ の問 3"
    assert got["leave1"] == ["答えを捨てて戻る", "まだ採点していません。もう一度押すと答えを捨ててトップへ戻ります。", False]
    assert got["leave2"] == [True, False]

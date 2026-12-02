"""テスト共通: scripts/ を sys.path に入れ、`import build` `import common` で読めるようにする。

見本のデータは tests/fixtures/（01.json＝○× の半面・03.json＝括弧・単位・順不同・赤字・手書き・選択の半面）。
data/pages/ がどれだけ増えても、build の確かめは見本で行うので結果が変わらない。
見本の page_map は fixture_page_map() で作る（01L・03L・04R だけが白紙でない。04R は転記していないので s1 は転記中）。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCS = REPO_ROOT / "docs"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

BLANK = {"doc": None, "page": None, "layout": "blank", "chapter": None, "others": []}


def fixture_page_map() -> dict:
    out = {f"{p:02d}{s}": dict(BLANK) for p in range(1, 35) for s in "LR"}
    out["01L"] = {"doc": "A", "page": None, "layout": "tf", "chapter": "s18", "others": ["s17", "s13"]}
    out["03L"] = {"doc": "B", "page": None, "layout": "print", "chapter": "s6", "others": ["s1"]}
    out["04R"] = {"doc": "B", "page": None, "layout": "print", "chapter": "s1", "others": []}
    return out


def make_sample(root: Path) -> dict[str, Path]:
    """見本一式を root の下に写す（テストごとに壊して試せるように）"""
    paths = {"pages": root / "pages", "related": root / "related", "page_map": root / "page_map.json",
             "allow": root / "doubled_allow.json", "js": root / "out" / "questions.js", "review": root / "out" / "review.md"}
    shutil.copytree(FIXTURES / "pages", paths["pages"])
    shutil.copytree(FIXTURES / "related", paths["related"])
    paths["page_map"].write_text(json.dumps(fixture_page_map(), ensure_ascii=False), encoding="utf-8")
    paths["allow"].write_text("{}", encoding="utf-8")
    return paths


def build_args(paths: dict[str, Path], *flags: str) -> list[str]:
    return [*flags, "--src", str(paths["pages"]), "--related", str(paths["related"]), "--page-map", str(paths["page_map"]),
            "--doubled-allow", str(paths["allow"]), "--out-js", str(paths["js"]), "--review", str(paths["review"])]


def read_questions_js(path: Path) -> dict:
    """build が書いた questions.js（const 名 = JSON; の行）を辞書にする"""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, _, value = line.removeprefix("const ").partition(" = ")
        out[name] = json.loads(value.rstrip(";"))
    return out


def node() -> str:
    found = shutil.which("node")
    if found is None:
        pytest.skip("node が無いので JS の確かめを飛ばす")
    return found


def run_js(tmp_path: Path, parts: list[str], name: str = "run.js") -> str:
    script = tmp_path / name
    script.write_text("\n".join(parts), encoding="utf-8")
    result = subprocess.run([node(), str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def run_screen(tmp_path: Path, data_js: str, scenario: str, before: str = "") -> dict:
    """画面（exam.js・study.js・app.js）を DOM の代わり（fixtures/dom_stub.js）の上で動かす。scenario が console.log した JSON を返す"""
    parts = [(FIXTURES / "dom_stub.js").read_text(encoding="utf-8"), before, data_js]
    parts += [(DOCS / name).read_text(encoding="utf-8") for name in ("core.js", "exam.js", "study.js", "app.js")]
    return json.loads(run_js(tmp_path, [*parts, scenario], "screen.js"))


@pytest.fixture
def sample(tmp_path: Path) -> dict[str, Path]:
    return make_sample(tmp_path)


@pytest.fixture(scope="session")
def real_build(tmp_path_factory) -> dict:
    """data/pages と data/related の今の中身を一時フォルダへ build した questions.js の中身"""
    import build
    out = tmp_path_factory.mktemp("real")
    assert build.main(["--partial", "--out-js", str(out / "q.js"), "--review", str(out / "r.md")]) == 0
    return read_questions_js(out / "q.js")


@pytest.fixture(scope="session")
def sample_build(tmp_path_factory) -> dict:
    """見本を build したもの（questions.js の中身・review.md・終了コード）"""
    import build
    paths = make_sample(tmp_path_factory.mktemp("sample"))
    code = build.main(build_args(paths, "--partial"))
    return {"code": code, "paths": paths, "data": read_questions_js(paths["js"]) if code == 0 else None,
            "review": paths["review"].read_text(encoding="utf-8") if code == 0 else ""}

#!/usr/bin/env python3
"""元の PDF → 半面の画像と、読むための小分けの画像（work/ 配下・git に入れない）。Pillow は使わない。

使い方:
  python3 scripts/render_pages.py              # 全 34 ページ
  python3 scripts/render_pages.py --pages 1-6  # ページを選ぶ

PDF の 1 ページは A3 横で、A4 の資料が左右に 2 つ並ぶ。各ページの /Rotate は 270 と 90 が交互だが、
pdftoppm は回転を反映して出すので、そのままで読める向きになる（1〜34 ページで確かめた）。
逆さに出るページがあれば data/page_map.json のその 2 つの半面に "flip": true を書く。左右を入れ替えて切り出し、
sips -r 180 で回す。
切り出しは pdftoppm の -x -y -W -H（回転後の画素の座標）で行う。

書き出すもの:
  work/halves/pNN-{L,R}.png        半面の全体（300dpi・A4 1 枚分 2480×3507）
  work/tiles/pNN-{L,R}-tK.png      半面を小分けにした読み用（300dpi）。layout が print・tf は全幅の横帯 5 段、
                                   slides は 2 列×3 段（スライド 1 枚ずつ）。blank の半面は作らない
  work/tiles/index.json           小分けの画像ごとの、半面の中の位置 [x0, y0, x1, y1]（300dpi の半面の画素）。
                                   細部は scripts/zoom.py にこの座標で範囲を渡して拡大する
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import PAGE_COUNT, parse_pages

REPO_ROOT = Path(__file__).resolve().parent.parent
PDF_PATH = REPO_ROOT / "source" / "nutrition.pdf"
WORK = REPO_ROOT / "work"
PAGE_MAP_PATH = REPO_ROOT / "data" / "page_map.json"
BASE_DPI = 300
BAND_COUNT = 5
BAND_OVERLAP = 0.10
# スライドの面の段と列（半面の高さ・幅に対する割合）。スライドの枠と下の番号が段の境目にかからないよう重ねる
SLIDE_ROWS = [(0.0, 0.39), (0.33, 0.70), (0.64, 1.0)]
SLIDE_COLS = [(0.0, 0.52), (0.48, 1.0)]
LAYOUTS = ("print", "slides", "tf", "blank")

Box = tuple[int, int, int, int]


def find_tool(name: str) -> str:
    for cand in (f"/opt/homebrew/bin/{name}", shutil.which(name)):
        if cand and Path(cand).exists():
            return cand
    raise SystemExit(f"{name} が見つからない（brew install poppler で入る）")


def page_size_pt(pdfinfo: str, pdf: Path, page: int) -> tuple[float, float]:
    """読める向き（回転を反映した後）のページの幅と高さ（pt）"""
    out = subprocess.run([pdfinfo, "-f", str(page), "-l", str(page), str(pdf)],
                         capture_output=True, text=True, check=True).stdout
    w = h = rot = None
    for line in out.splitlines():
        head, _, value = line.partition(":")
        if head == f"Page {page:4d} size":
            w, h = (float(x) for x in value.split("pts")[0].split(" x "))
        elif head == f"Page {page:4d} rot":
            rot = int(value.strip())
    if w is None or rot is None:
        raise SystemExit(f"{page} ページの大きさを pdfinfo から読めない")
    return (h, w) if rot % 180 == 90 else (w, h)


def load_page_map(path: Path) -> dict[str, dict]:
    """{"03L": {"layout": ..., "flip": ...}, ...}。無ければ空（全部 print・flip なしとして出す）。形が違えば止める"""
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"{path} を JSON として読めない（{exc}）") from exc
    if not isinstance(raw, dict) or not all(isinstance(v, dict) for v in raw.values()):
        raise SystemExit(f"{path} は {{\"03L\": {{...}}}} の形にする")
    return raw


def sides_of(page: int, page_map: dict[str, dict]) -> list[str]:
    return ["F"] if f"{page:02d}F" in page_map else ["L", "R"]


def half_size(page_pt: tuple[float, float], side: str, dpi: int = BASE_DPI) -> tuple[int, int]:
    w, h = page_pt
    return round(w * dpi / 72 / (1 if side == "F" else 2)), round(h * dpi / 72)


def display_box(page_pt: tuple[float, float], side: str, box: Box, flip: bool, dpi: int) -> Box:
    """半面の中の範囲（300dpi の画素）→ pdftoppm に渡す、ページ全体の中の範囲（dpi の画素・回転後）。
    逆さのページ（flip）は、読める向きの座標 (X, Y) が出力の (幅 - X, 高さ - Y) にあたる"""
    w_pt, h_pt = page_pt
    half_w = w_pt * BASE_DPI / 72 / (1 if side == "F" else 2)
    full_w, full_h = w_pt * BASE_DPI / 72, h_pt * BASE_DPI / 72
    off = half_w if side == "R" else 0
    x0, y0, x1, y1 = off + box[0], box[1], off + box[2], box[3]
    if flip:
        x0, y0, x1, y1 = full_w - x1, full_h - y1, full_w - x0, full_h - y0
    s = dpi / BASE_DPI
    return round(x0 * s), round(y0 * s), round(x1 * s), round(y1 * s)


def tile_boxes(layout: str, size: tuple[int, int]) -> list[Box]:
    """読み用の小分けの範囲（300dpi の半面の画素）。print・tf は全幅の横帯、slides は 2 列×3 段、blank は作らない"""
    w, h = size
    if layout == "blank":
        return []
    if layout == "slides":
        return [(round(c0 * w), round(r0 * h), round(c1 * w), round(r1 * h))
                for r0, r1 in SLIDE_ROWS for c0, c1 in SLIDE_COLS]
    band = h / (BAND_COUNT - (BAND_COUNT - 1) * BAND_OVERLAP)
    out = []
    for i in range(BAND_COUNT):
        top = round(i * band * (1 - BAND_OVERLAP))
        bottom = h if i == BAND_COUNT - 1 else min(h, round(top + band))
        out.append((0, top, w, bottom))
    return out


def crop(pdftoppm: str, pdf: Path, page: int, dpi: int, box: Box, out: Path, flip: bool) -> None:
    """ページの一部を png にする。flip なら 180 度回す（sips）"""
    x0, y0, x1, y1 = box
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "crop"
        subprocess.run([pdftoppm, "-r", str(dpi), "-x", str(x0), "-y", str(y0), "-W", str(x1 - x0), "-H", str(y1 - y0),
                        "-png", "-f", str(page), "-l", str(page), "-singlefile", str(pdf), str(prefix)],
                       check=True, capture_output=True)
        made = prefix.with_suffix(".png")
        if flip:
            subprocess.run(["sips", "-r", "180", str(made), "--out", str(made)], check=True, capture_output=True)
        shutil.move(str(made), out)


def render_page(tools: dict[str, str], page: int, page_map: dict[str, dict], index: dict[str, list[int]]) -> list[str]:
    """1 ページの半面と小分けを書き出す。返すのは書いた半面の名前"""
    page_pt = page_size_pt(tools["pdfinfo"], PDF_PATH, page)
    done = []
    for side in sides_of(page, page_map):
        entry = page_map.get(f"{page:02d}{side}", {})
        layout = entry.get("layout") if entry.get("layout") in LAYOUTS else "print"
        flip = entry.get("flip") is True
        size = half_size(page_pt, side)
        name = f"p{page:02d}-{side}"
        whole = (0, 0, *size)
        crop(tools["pdftoppm"], PDF_PATH, page, BASE_DPI, display_box(page_pt, side, whole, flip, BASE_DPI),
             WORK / "halves" / f"{name}.png", flip)
        for k, box in enumerate(tile_boxes(layout, size), 1):
            tile = f"{name}-t{k}.png"
            crop(tools["pdftoppm"], PDF_PATH, page, BASE_DPI, display_box(page_pt, side, box, flip, BASE_DPI),
                 WORK / "tiles" / tile, flip)
            index[tile] = list(box)
        done.append(f"{name}（{layout}{'・flip' if flip else ''}）")
    return done


def read_index(path: Path) -> dict[str, list[int]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PDF を半面と読み用の小分けの画像にする（work/ に書く）")
    parser.add_argument("--pages", help=f"1〜{PAGE_COUNT} のページ（例: 1-6 / 3,10-12）。省略すると全ページ")
    args = parser.parse_args(argv)
    if not PDF_PATH.exists():
        print(f"元の PDF がない: {PDF_PATH}", file=sys.stderr)
        return 1
    try:
        pages = parse_pages(args.pages) if args.pages else list(range(1, PAGE_COUNT + 1))
    except ValueError as exc:
        print(f"--pages: {exc}", file=sys.stderr)
        return 2
    page_map = load_page_map(PAGE_MAP_PATH)
    tools = {"pdftoppm": find_tool("pdftoppm"), "pdfinfo": find_tool("pdfinfo")}
    index_path = WORK / "tiles" / "index.json"
    index = read_index(index_path)
    for page in pages:
        for old in (WORK / "tiles").glob(f"p{page:02d}-*-t*.png"):   # 作り直すページの古い小分けを残さない
            old.unlink()
            index.pop(old.name, None)
        try:
            done = render_page(tools, page, page_map, index)
        except subprocess.CalledProcessError as exc:
            print(f"{page} ページを画像にできなかった（{exc}）", file=sys.stderr)
            return 1
        print(f"p{page:02d}: " + "・".join(done))
    index_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [f"  {json.dumps(name)}: {json.dumps(box)}" for name, box in sorted(index.items())]
    index_path.write_text("{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

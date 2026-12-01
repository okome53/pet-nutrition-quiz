#!/usr/bin/env python3
"""半面の一部を高い解像度で切り出す（細かい字・薄い赤字・手書きを読むため）。work/zoom/ に書く。

使い方:
  python3 scripts/zoom.py --page 3 --half L --box 300,1200,1500,1500 --dpi 450

--box は半面の中の範囲 x0,y0,x1,y1。単位は 300dpi の半面の画素（work/halves/pNN-L.png の座標。
work/tiles/index.json に小分けの画像ごとの位置が同じ座標で書いてある）。
data/page_map.json で flip のページは、読める向きの座標で指定すればよい（切り出してから 180 度回す）。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from common import PAGE_COUNT
from render_pages import (PAGE_MAP_PATH, PDF_PATH, WORK, crop, display_box, find_tool, half_size, load_page_map,
                          page_size_pt, sides_of)

MAX_DPI = 1200


def parse_box(text: str, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """「x0,y0,x1,y1」→ 整数 4 つ。半面の外・幅や高さが 0 以下なら ValueError"""
    m = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", text)
    if not m:
        raise ValueError(f"--box は x0,y0,x1,y1 の 4 つの整数（例: 300,1200,1500,1500）: {text!r}")
    x0, y0, x1, y1 = (int(v) for v in m.groups())
    w, h = size
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise ValueError(f"--box は半面（幅 {w}・高さ {h}）の中で、x0 < x1・y0 < y1 にする: {text!r}")
    return x0, y0, x1, y1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="半面の一部を拡大して work/zoom/ に書く")
    parser.add_argument("--page", type=int, required=True, help=f"PDF のページ（1〜{PAGE_COUNT}）")
    parser.add_argument("--half", required=True, choices=["L", "R", "F"], help="左 L・右 R・分かれていない F")
    parser.add_argument("--box", required=True, help="x0,y0,x1,y1（300dpi の半面の画素）")
    parser.add_argument("--dpi", type=int, default=450, help=f"切り出す解像度（300〜{MAX_DPI}・既定 450）")
    args = parser.parse_args(argv)
    if not 1 <= args.page <= PAGE_COUNT:
        print(f"--page は 1〜{PAGE_COUNT}", file=sys.stderr)
        return 2
    if not 300 <= args.dpi <= MAX_DPI:
        print(f"--dpi は 300〜{MAX_DPI}", file=sys.stderr)
        return 2
    if not PDF_PATH.exists():
        print(f"元の PDF がない: {PDF_PATH}", file=sys.stderr)
        return 1
    page_map = load_page_map(PAGE_MAP_PATH)
    if args.half not in sides_of(args.page, page_map):
        print(f"{args.page} ページに半面 {args.half} は無い（{'・'.join(sides_of(args.page, page_map))}）", file=sys.stderr)
        return 2
    page_pt = page_size_pt(find_tool("pdfinfo"), PDF_PATH, args.page)
    try:
        box = parse_box(args.box, half_size(page_pt, args.half))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    flip = page_map.get(f"{args.page:02d}{args.half}", {}).get("flip") is True
    out = WORK / "zoom" / f"p{args.page:02d}-{args.half}_{'-'.join(map(str, box))}_{args.dpi}dpi.png"
    try:
        crop(find_tool("pdftoppm"), PDF_PATH, args.page, args.dpi, display_box(page_pt, args.half, box, flip, args.dpi),
             out, flip)
    except subprocess.CalledProcessError as exc:
        print(f"切り出せなかった（{exc}）", file=sys.stderr)
        return 1
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

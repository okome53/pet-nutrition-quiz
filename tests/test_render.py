"""scripts/render_pages.py と scripts/zoom.py の分け方（半面・横帯・スライドの 2 列×3 段・逆さのページ）と入力の検査。
PDF と pdftoppm がある環境では、実際に小さく切り出して大きさも確かめる。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import render_pages
import zoom

A3_LANDSCAPE = (1190.4, 841.68)   # 読める向きの 1 ページ（pt）


def test_half_size_is_a4_at_300dpi() -> None:
    assert render_pages.half_size(A3_LANDSCAPE, "L") == (2480, 3507)
    assert render_pages.half_size(A3_LANDSCAPE, "F") == (4960, 3507)


def test_print_bands_cover_the_half_with_overlap() -> None:
    boxes = render_pages.tile_boxes("print", (2480, 3507))
    assert len(boxes) == render_pages.BAND_COUNT
    assert all(b[0] == 0 and b[2] == 2480 for b in boxes)   # 全幅の横帯
    assert boxes[0][1] == 0 and boxes[-1][3] == 3507
    for a, b in zip(boxes, boxes[1:]):
        assert b[1] < a[3]                                  # 隣の帯と重なる（境目の行を切らない）
    assert render_pages.tile_boxes("tf", (2480, 3507)) == boxes
    assert render_pages.tile_boxes("blank", (2480, 3507)) == []


def test_slide_tiles_are_two_columns_three_rows() -> None:
    boxes = render_pages.tile_boxes("slides", (2480, 3507))
    assert len(boxes) == 6
    assert {b[0] for b in boxes} == {0, round(0.48 * 2480)} and {b[2] for b in boxes} == {round(0.52 * 2480), 2480}
    assert boxes[0][1] == 0 and boxes[-1][3] == 3507
    assert all(b[3] - b[1] <= 0.4 * 3507 for b in boxes)


def test_display_box_left_right_and_scale() -> None:
    assert render_pages.display_box(A3_LANDSCAPE, "L", (0, 0, 2480, 3507), False, 300) == (0, 0, 2480, 3507)
    assert render_pages.display_box(A3_LANDSCAPE, "R", (0, 0, 2480, 3507), False, 300) == (2480, 0, 4960, 3507)
    assert render_pages.display_box(A3_LANDSCAPE, "R", (100, 200, 300, 400), False, 450) == (3870, 300, 4170, 600)


def test_display_box_flip_swaps_sides() -> None:
    """逆さのページでは、読める向きの左の半面は、出力の右側にある（180 度回っている）"""
    assert render_pages.display_box(A3_LANDSCAPE, "L", (0, 0, 2480, 3507), True, 300) == (2480, 0, 4960, 3507)
    assert render_pages.display_box(A3_LANDSCAPE, "R", (0, 0, 100, 50), True, 300) == (2380, 3457, 2480, 3507)


def test_page_map_reading(tmp_path: Path) -> None:
    path = tmp_path / "pm.json"
    assert render_pages.load_page_map(path) == {}
    path.write_text(json.dumps({"05F": {"layout": "print"}}), encoding="utf-8")
    pm = render_pages.load_page_map(path)
    assert render_pages.sides_of(5, pm) == ["F"] and render_pages.sides_of(6, pm) == ["L", "R"]
    path.write_text("[1]", encoding="utf-8")
    with pytest.raises(SystemExit):
        render_pages.load_page_map(path)


@pytest.mark.parametrize(("text", "ok"), [("0,0,10,10", True), (" 300, 1200 ,1500,1500", True), ("0,0,2480,3507", True),
                                          ("10,10,5,20", False), ("0,0,2481,10", False), ("a,b,c,d", False), ("1,2,3", False)])
def test_zoom_box_is_checked(text: str, ok: bool) -> None:
    if ok:
        assert len(zoom.parse_box(text, (2480, 3507))) == 4
    else:
        with pytest.raises(ValueError):
            zoom.parse_box(text, (2480, 3507))


def test_real_page_map_layouts_are_known() -> None:
    pm = render_pages.load_page_map(render_pages.PAGE_MAP_PATH)
    assert {v["layout"] for v in pm.values()} <= set(render_pages.LAYOUTS)
    assert not any(v.get("flip") for v in pm.values())   # 1〜34 ページはどれも pdftoppm のままで正立していた


def test_crop_really_cuts_the_requested_size(tmp_path: Path) -> None:
    """元の PDF があれば、1 ページ右の小さな範囲を 450dpi で切り出し、大きさが合うことを見る"""
    if not render_pages.PDF_PATH.exists() or shutil.which("pdftoppm") is None:
        pytest.skip("元の PDF か pdftoppm が無い")
    tools = render_pages.find_tool("pdftoppm"), render_pages.find_tool("pdfinfo")
    page_pt = render_pages.page_size_pt(tools[1], render_pages.PDF_PATH, 2)
    assert render_pages.half_size(page_pt, "R") == (2480, 3507)
    out = tmp_path / "z.png"
    render_pages.crop(tools[0], render_pages.PDF_PATH, 2, 450,
                      render_pages.display_box(page_pt, "R", (100, 200, 300, 260), False, 450), out, False)
    info = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(out)], capture_output=True, text=True).stdout
    assert "pixelWidth: 300" in info and "pixelHeight: 90" in info

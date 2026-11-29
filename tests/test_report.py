"""Báo cáo Excel nhận văn bản bên ngoài nên phải coi nó là dữ liệu thuần."""

import io

import pytest
from openpyxl import load_workbook

from vnaddress import extractor as EA
from vnaddress.report import build_workbook


def round_trip(chunks):
    buf = io.BytesIO()
    build_workbook(chunks, EA.extract(chunks)["locations"]).save(buf)
    buf.seek(0)
    return load_workbook(buf)


@pytest.mark.parametrize("chunk", [
    '=HYPERLINK("http://example.com","x")',
    "=1+1, phường Điện Biên, quận Ba Đình, Hà Nội",
    "+1", "-1", "@SUM(1)",
])
def test_no_cell_becomes_a_formula(chunk):
    wb = round_trip([chunk])
    for ws in wb:
        for row in ws.iter_rows():
            assert all(c.data_type != "f" for c in row)
    assert wb["Nguồn"]["A2"].value == chunk


def test_control_characters_do_not_break_the_file():
    wb = round_trip(["a\x00b\x0bc"])
    assert wb["Nguồn"]["A2"].value == "abc"

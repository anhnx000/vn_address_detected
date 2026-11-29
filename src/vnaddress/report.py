"""Dựng workbook Excel diễn giải kết quả — dùng cho endpoint /v1/extract.xlsx.

Cùng bố cục 15 cột với báo cáo chạy offline: người đọc quét trái sang phải là
thấy "câu gốc -> máy rút ra cái gì -> có tin được không".
"""

from __future__ import annotations

import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

STATUS_VI = {
    "ok": "Đầy đủ",
    "partial": "Thiếu cấp dưới",
    "ambiguous": "Không xác định được",
    "not_found": "Không có trong danh mục",
    "inferred": "Suy luận, không có trong văn bản",
}
STATUS_FILL = {"ok": "C6EFCE", "partial": "FFEB9C", "ambiguous": "FFD8A8",
               "not_found": "FFC7CE", "inferred": "D9E1F2"}

HEADERS = ["ĐẦU VÀO — Câu chứa địa chỉ", "KẾT QUẢ — Địa chỉ hành chính",
           "Mức độ đầy đủ", "Phường / Xã", "Quận / Huyện", "Tỉnh / Thành phố",
           "Thời kỳ", "Nguồn", "Đoạn số", "Vị trí ký tự", "Tên đường",
           "Tên chuẩn hoá", "Mã hành chính", "Vĩ độ", "Kinh độ"]
WIDTHS = [64, 36, 22, 20, 19, 24, 18, 14, 8, 13, 20, 34, 16, 11, 11]

SOURCE_RE = re.compile(r"^\s*\*\*\[SOURCE\]\*\*\s*([^\s:]+)\s*:")
HEAD_FILL = PatternFill("solid", fgColor="305496")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

ERA_VI = {"legacy": "trước sáp nhập", "from_2025": "sau sáp nhập 2025"}


def source_of(chunk: str) -> str:
    m = SOURCE_RE.match(chunk)
    return m.group(1) if m else "—"


def sentence_around(chunk: str, start: int, end: int) -> str:
    m = SOURCE_RE.match(chunk)
    floor = m.end() if m else 0
    left = max(chunk.rfind(".", floor, start), chunk.rfind("\n", floor, start),
               floor - 1) + 1
    right = min([i for i in (chunk.find(".", end), chunk.find("\n", end))
                 if i != -1] or [len(chunk)])
    text = chunk[left:start].strip() + "【" + chunk[start:end] + "】" + chunk[end:right]
    return text.replace("\n", " ").replace("**", "").replace("*", "").strip()


def put(ws, row, column, value):
    """Ghi dữ liệu vào ô. Chuỗi luôn là văn bản, KHÔNG BAO GIỜ là công thức.

    Nội dung đến từ văn bản bên ngoài: để nguyên thì "=HYPERLINK(...)" thành
    công thức chạy trên máy người mở file, còn ký tự điều khiển làm hỏng cả file.
    """
    if not isinstance(value, str):
        return ws.cell(row=row, column=column, value=value)
    c = ws.cell(row=row, column=column)
    c.value = ILLEGAL_CHARACTERS_RE.sub("", value)
    c.data_type = "s"
    c.quotePrefix = True
    return c


def header(ws, headers, widths, row=1):
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(row=row, column=i, value=h)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(horizontal="center", vertical="center",
                                wrap_text=True)
        c.border = BORDER
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[row].height = 30


def build_workbook(chunks, locations):
    wb = Workbook()
    wb.remove(wb.active)

    # --- Địa chỉ
    ws = wb.create_sheet("Địa chỉ")
    header(ws, HEADERS, WIDTHS)
    ws.freeze_panes = "C2"
    r = 1
    for loc in locations:
        r += 1
        chunk = chunks[loc["chunk_index"]]
        display = loc["value"]
        if loc.get("status") == "inferred":
            display = ", ".join(x for x in (loc["value"], loc.get("ward"),
                                            loc.get("district"),
                                            loc.get("province")) if x)
        norm = ", ".join(x for x in (loc.get("ward_norm"),
                                     loc.get("district_norm"),
                                     loc.get("province_norm")) if x)
        codes = "/".join(x for x in (loc.get("province_code"),
                                     loc.get("district_code"),
                                     loc.get("ward_code")) if x)
        row = [
            sentence_around(chunk, loc["start_position"], loc["end_position"]),
            display,
            STATUS_VI.get(loc["status"], loc["status"]),
            loc.get("ward") or "",
            loc.get("district") or "",
            loc.get("province") or "",
            ERA_VI.get(loc.get("admin_era"), ""),
            source_of(chunk),
            loc["chunk_index"],
            f"{loc['start_position']}–{loc['end_position']}",
            loc.get("street") or "",
            norm,
            codes,
            loc.get("latitude") or "",
            loc.get("longitude") or "",
        ]
        for i, v in enumerate(row, start=1):
            c = put(ws, r, i, v)
            c.border = BORDER
            c.alignment = Alignment(vertical="top", wrap_text=i in (1, 2, 12))
        fill = STATUS_FILL.get(loc["status"])
        if fill:
            ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor=fill)
        ws.row_dimensions[r].height = 46
    if r > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{r}"
    else:
        ws.cell(row=2, column=1, value="Không tìm thấy địa chỉ nào.")

    # --- Nguồn
    src = wb.create_sheet("Nguồn")
    header(src, ["ĐẦU VÀO — Nội dung đoạn", "Đoạn số", "Nguồn", "Số ký tự",
                  "Số địa chỉ tìm được"], [120, 9, 16, 11, 20])
    src.freeze_panes = "B2"
    per = {}
    for l in locations:
        per[l["chunk_index"]] = per.get(l["chunk_index"], 0) + 1
    rr = 1
    for i, ch in enumerate(chunks):
        rr += 1
        for col, v in enumerate([ch.replace("\n", " ⏎ "), i, source_of(ch),
                                 len(ch), per.get(i, 0)], start=1):
            c = put(src, rr, col, v)
            c.border = BORDER
            c.alignment = Alignment(vertical="top", wrap_text=(col == 1))
            if col == 5 and v == 0:
                c.font = Font(color="9C9C9C")
        src.row_dimensions[rr].height = 46
    src.auto_filter.ref = f"A1:E{rr}"

    # --- Giải thích
    lg = wb.create_sheet("Giải thích")
    lg.column_dimensions["A"].width = 30
    lg.column_dimensions["B"].width = 96
    lg["A1"] = "BÁO CÁO TRÍCH XUẤT ĐỊA CHỈ"
    lg["A1"].font = Font(bold=True, size=14)
    lg["A2"] = "Ngày xuất"
    lg["B2"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    lg["A3"] = "Số đoạn / số địa chỉ"
    lg["B3"] = f"{len(chunks)} đoạn, {len(locations)} địa chỉ"
    n = 4
    for k, v in [
        ("Mức độ đầy đủ", "Xem bảng bên dưới. Chỉ dòng 'Đầy đủ' dùng được ngay."),
        ("Phường / Quận / Tỉnh", "Giữ ĐÚNG NGUYÊN VĂN cách viết trong nguồn. "
                                 "'TP.HCM' và 'Thành phố Hồ Chí Minh' là cùng "
                                 "một nơi — dùng cột 'Tên chuẩn hoá' để đối chiếu."),
        ("Thời kỳ", "Việt Nam bỏ cấp quận/huyện từ 1/7/2025. Dòng 'sau sáp nhập "
                    "2025' có cột Quận/Huyện trống là ĐÚNG, không phải thiếu."),
        ("Vị trí ký tự", "Địa chỉ nằm ở ký tự thứ mấy của đoạn đó, dùng để tìm "
                         "lại chính xác trong sheet 'Nguồn'."),
        ("Câu chứa địa chỉ", "Phần trong 【 】 là đoạn được trích xuất."),
        ("Vĩ độ / Kinh độ", "Toạ độ trung tâm phường/quận, không phải toạ độ số nhà."),
    ]:
        n += 1
        lg.cell(row=n, column=1, value=k).font = Font(bold=True)
        lg.cell(row=n, column=2, value=v).alignment = Alignment(
            wrap_text=True, vertical="top")
        lg.row_dimensions[n].height = 32
    n += 2
    lg.cell(row=n, column=1, value="Ý nghĩa 'Mức độ đầy đủ'").font = Font(
        bold=True, size=12)
    for key, note in [
        ("ok", "Có phường/xã và tra được trong danh mục hành chính."),
        ("partial", "Chỉ tới cấp tỉnh/huyện, thiếu cấp dưới."),
        ("ambiguous", "Có phường nhưng không đủ thông tin định vị."),
        ("not_found", "Ghi đủ cấp nhưng danh mục không có đơn vị này."),
        ("inferred", "Suy luận từ ngữ cảnh, KHÔNG có trong câu gốc. Cần kiểm tra."),
    ]:
        n += 1
        c = lg.cell(row=n, column=1, value=STATUS_VI[key])
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor=STATUS_FILL[key])
        lg.cell(row=n, column=2, value=note).alignment = Alignment(
            wrap_text=True, vertical="top")
        lg.row_dimensions[n].height = 28
    return wb

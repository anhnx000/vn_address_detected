"""Sinh bộ benchmark KHÓ, nhắm đúng những chỗ pipeline hiện tại còn thủng.

    python -m tools.make_hard

Ba bộ benchmark hiện có đều đã 100% nên không đo được gì thêm. Bộ này cố tình
chọn các dạng mà cách tra danh mục theo tiền tố KHÔNG bắt được, để trả lời câu
hỏi: thêm model NER vào có cải thiện không, và cải thiện bao nhiêu.

Ba nhóm:

  A. KHÔNG CÓ TIỀN TỐ — "Số 1 Độc Lập, Điện Biên, Ba Đình, Hà Nội".
     Rất phổ biến trong biểu mẫu, danh bạ, đơn hàng. Hiện chỉ nhận được tên
     tỉnh trần, còn phường/quận trần thì bỏ qua (cố ý: 'Ba Đình Square',
     'hồ Hoàn Kiếm' là địa danh chứ không phải địa chỉ).

  B. SAI CHÍNH TẢ / KHÔNG CÓ TRONG DANH MỤC — "phường Điện Biêng".
     Tra danh mục theo định nghĩa không thấy; hiện chỉ bắt được nhờ luật viết
     hoa, nên viết thường hay không dấu là mất.

  C. TỈNH MỘT ÂM TIẾT VIẾT THƯỜNG — "chi nhánh tại huế".
     Chỉ có đúng một tỉnh như vậy (Huế) nhưng là ca kinh điển của việc bỏ dấu
     gây nhập nhằng ('hoa huệ' cũng thành 'hue').
"""

import argparse
import json
from pathlib import Path
import random
import re
import unicodedata

from vietnamadminunits.database import query



def unaccent(s):
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def strip_type(s):
    return re.sub(r"^(?:Thành phố|Thị trấn|Thị xã|Đặc khu|Phường|Xã|Quận|"
                  r"Huyện|Tỉnh)\s+", "", s, flags=re.IGNORECASE)


TEMPLATES_A = [
    "Địa chỉ: số {n} {street}, {addr}.",
    "Giao hàng đến {addr}, người nhận vắng mặt.",
    "Hộ khẩu thường trú: {addr}.",
    "Cửa hàng ở {addr}, mở cửa cả tuần.",
    "Nơi sinh: {addr}.",
]
TEMPLATES_B = [
    "Trụ sở tại {addr}, theo giấy phép cũ.",
    "Địa chỉ ghi trên hoá đơn là {addr}.",
    "Hồ sơ khai {addr} nhưng chưa xác minh.",
]
TEMPLATES_C = [
    "Chi nhánh miền Trung đặt tại {addr}, khai trương tháng sau.",
    "Đơn hàng chuyển về {addr} trong 3 ngày.",
    "Văn phòng đại diện ở {addr}.",
]

STREETS = ["Nguyễn Huệ", "Lê Lợi", "Trần Hưng Đạo", "Hai Bà Trưng",
           "Lý Thường Kiệt", "Quang Trung", "Điện Biên Phủ", "Hùng Vương"]

NOISE = [
    "**[SOURCE]** news : The office will reopen next Monday after renovation.",
    "**[SOURCE]** youtube :  chỗ  này  đông  lắm  các  bạn  ơi\n{ts:33} \n "
    "nên  đi  sớm  nhé.",
    "**[SOURCE]** forum : Ai biết giờ mở cửa không ạ, mình định ghé cuối tuần.",
]


def typo(name: str) -> str:
    """Thêm một lỗi gõ vào âm cuối để tên không còn trong danh mục."""
    words = name.split()
    last = words[-1]
    return " ".join(words[:-1] + [last + "g" if not last.endswith("g")
                                  else last + "h"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--output", default="build/benchmark_hard.json")
    ap.add_argument("--per-group", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20260731)
    args = ap.parse_args()

    rnd = random.Random(args.seed)
    rows = query("SELECT province, district, ward, provinceShort, "
                 "districtShort, wardShort FROM admin_units_legacy")
    rnd.shuffle(rows)
    hue = [r for r in rows if r["provinceShort"] == "Huế"]

    cases = []

    # --- nhóm A: không có tiền tố cấp nào
    for r in rows[:args.per_group]:
        w, d, p = (strip_type(r["wardShort"]), strip_type(r["districtShort"]),
                   r["provinceShort"])
        d = re.sub(r"\s*\([^)]*\)$", "", d)
        addr = f"{w}, {d}, {p}"
        body = rnd.choice(TEMPLATES_A).format(
            n=rnd.randint(1, 200), street=rnd.choice(STREETS), addr=addr)
        if rnd.random() < 0.4:
            body = unaccent(body)
            addr = unaccent(addr)
        chunk = f"**[SOURCE]** form : {body}"
        if chunk.count(addr) != 1:
            continue
        s = chunk.index(addr)
        cases.append({
            "id": f"H{len(cases)+1:03d}", "group": "A. không có tiền tố",
            "chunks_original": [chunk, rnd.choice(NOISE)],
            "expected": [{"value": addr, "chunk_index": 0,
                          "start_position": s, "end_position": s + len(addr)}],
        })

    # --- nhóm B: tên sai chính tả, không có trong danh mục
    for r in rows[args.per_group:args.per_group * 2]:
        w = f"phường {typo(strip_type(r['wardShort']))}"
        d = f"quận {re.sub(r'[(].*', '', strip_type(r['districtShort'])).strip()}"
        addr = f"{w}, {d}, {r['provinceShort']}"
        body = rnd.choice(TEMPLATES_B).format(addr=addr)
        if rnd.random() < 0.5:
            body, addr = body.lower(), addr.lower()
        chunk = f"**[SOURCE]** hoadon : {body}"
        if chunk.count(addr) != 1:
            continue
        s = chunk.index(addr)
        cases.append({
            "id": f"H{len(cases)+1:03d}", "group": "B. sai chính tả",
            "chunks_original": [chunk, rnd.choice(NOISE)],
            "expected": [{"value": addr, "chunk_index": 0,
                          "start_position": s, "end_position": s + len(addr)}],
        })

    # --- nhóm C: tỉnh một âm tiết viết thường, đứng một mình
    for i in range(args.per_group):
        r = hue[i % len(hue)]
        addr = "huế"
        body = TEMPLATES_C[i % len(TEMPLATES_C)].format(addr=addr)
        chunk = f"**[SOURCE]** tin{i} : {body}"
        if chunk.count(addr) != 1:
            continue
        s = chunk.index(addr)
        cases.append({
            "id": f"H{len(cases)+1:03d}", "group": "C. tỉnh 1 âm tiết thường",
            "chunks_original": [chunk, rnd.choice(NOISE)],
            "expected": [{"value": addr, "chunk_index": 0,
                          "start_position": s, "end_position": s + len(addr)}],
        })

    for c in cases:
        for e in c["expected"]:
            got = c["chunks_original"][e["chunk_index"]][
                e["start_position"]:e["end_position"]]
            assert got == e["value"], (c["id"], got, e["value"])

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    json.dump(cases, open(args.output, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    from collections import Counter
    print(f"-> {args.output}")
    print(f"   {len(cases)} case: {dict(Counter(c['group'] for c in cases))}")
    for g in sorted({c["group"] for c in cases}):
        ex = next(c for c in cases if c["group"] == g)
        print(f"\n   [{g}] {ex['expected'][0]['value']!r}")
        print(f"      {ex['chunks_original'][0][:110]}")


if __name__ == "__main__":
    main()

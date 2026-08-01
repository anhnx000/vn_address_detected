"""Sinh benchmark "bẩn": lấy 500 case sạch rồi viết lại địa chỉ theo các kiểu
gõ có thật ngoài đời — không dấu, viết thường, viết tắt P./Q., chú thích trong
ngoặc, viết hoa toàn bộ.

    python -m tools.make_messy

Đây là bộ đo thứ hai, quan trọng hơn bộ sạch: dữ liệu logistics/e-commerce
hiếm khi viết chuẩn như danh mục nhà nước.
"""

import argparse
import json
from pathlib import Path
import re
import unicodedata
from collections import Counter


TYPES = ["Thành phố", "Thị trấn", "Thị xã", "Đặc khu", "Phường", "Xã",
         "Quận", "Huyện", "Tỉnh"]

ABBR = {"phường": "P.", "xã": "X.", "thị trấn": "TT.", "quận": "Q.",
        "huyện": "H.", "thị xã": "TX.", "thành phố": "TP.", "tỉnh": ""}


def unaccent(s):
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def abbreviate(s):
    out = s
    for full, ab in sorted(ABBR.items(), key=lambda x: -len(x[0])):
        out = re.sub(rf"\b{full}\s+", (ab + " ") if ab else "", out,
                     flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def parenthesise(s):
    """Chèn chú thích sau cấp đầu tiên: 'phường X (cũ), quận Y, ...'."""
    parts = s.split(", ")
    if len(parts) < 2:
        return s
    parts[0] += " (cũ)"
    return ", ".join(parts)


STYLES = [
    ("không dấu", unaccent),
    ("viết thường", str.lower),
    ("viết tắt P./Q.", abbreviate),
    ("ngoặc chú thích", parenthesise),
    ("VIẾT HOA", str.upper),
    ("không dấu + thường", lambda s: unaccent(s).lower()),
    ("viết tắt + không dấu", lambda s: unaccent(abbreviate(s))),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", default="build/benchmark500.json")
    ap.add_argument("-o", "--output", default="build/benchmark_messy.json")
    args = ap.parse_args()

    cases = json.load(open(args.input, encoding="utf-8"))
    out, skipped = [], 0

    for i, c in enumerate(cases):
        style_name, fn = STYLES[i % len(STYLES)]
        chunks = list(c["chunks_original"])
        expected = []
        ok = True
        for e in c["expected"]:
            ci = e["chunk_index"]
            old, new = e["value"], fn(e["value"])
            if chunks[ci].count(old) != 1:
                ok = False
                break
            chunks[ci] = chunks[ci].replace(old, new)
            start = chunks[ci].index(new)
            # các cấp con sau khi biến đổi. Chú thích trong ngoặc KHÔNG thuộc
            # tên đơn vị: 'xã Suối Giàng (cũ)' thì ward vẫn là 'xã Suối Giàng'.
            parts = [re.sub(r"\s*\([^)]*\)\s*$", "", p) for p in new.split(", ")]
            expected.append({
                "ward": parts[0] if e["ward"] else None,
                "value": new,
                "status": "ok",
                "district": (parts[1] if e["district"] and len(parts) > 2
                             else None),
                "province": parts[-1] if e["province"] else None,
                "chunk_index": ci,
                "start_position": start,
                "end_position": start + len(new),
            })
        if not ok or not expected:
            skipped += 1
            continue
        out.append({**c, "id": f"M{len(out)+1:03d}", "style": style_name,
                    "chunks_original": chunks, "expected": expected})

    for c in out:
        for e in c["expected"]:
            got = c["chunks_original"][e["chunk_index"]][
                e["start_position"]:e["end_position"]]
            assert got == e["value"], (c["id"], got, e["value"])

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(args.output, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"-> {args.output}")
    print(f"   {len(out)} case ({skipped} bỏ qua vì chuỗi không duy nhất)")
    print(f"   {sum(len(c['expected']) for c in out)} địa chỉ cần tìm")
    print(f"   kiểu gõ: {dict(Counter(c['style'] for c in out))}")


if __name__ == "__main__":
    main()

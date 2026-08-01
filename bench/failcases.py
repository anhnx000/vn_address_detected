"""Bộ case biên đã biết là yếu — theo dõi cái nào đã sửa được.

    python -m bench.failcases            # bảng trạng thái
    python -m bench.failcases -v         # kèm lý do vì sao khó

Khác ``eval_testcases``: đây KHÔNG phải bộ hồi quy phải xanh hết. Mỗi case là
một điểm yếu đã ghi nhận (không dấu, viết thường, viết tắt...) kèm lời giải
thích. Chạy để biết thay đổi vừa rồi sửa được thêm case nào — hoặc làm hỏng
case nào đang chạy được. Vì vậy lệnh này luôn thoát 0.

Trước đây bộ này chỉ được chạy gián tiếp trong sheet "Điểm yếu" của
``export_excel.py``; file đó đã bỏ nên logic dời về đây.
"""

import argparse
import json

from deploy.src import extractor as EA

import paths


def run(cases):
    """Trả về list (case, các value hệ trả về, đạt hay không)."""
    out = []
    for c in cases:
        locs = EA.extract([f"**[SOURCE]** t : {c['text']}"])["locations"]
        vals = [l["value"] for l in locs]
        ok = (c["want_value"] in vals
              and len(locs) == c.get("want_count", len(locs)))
        out.append((c, vals, ok))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-f", "--file", default=paths.FAILCASES)
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="in thêm lý do vì sao case này khó")
    args = ap.parse_args()

    cases = json.loads(open(args.file, encoding="utf-8").read())
    res = run(cases)
    n_ok = sum(1 for *_, ok in res)

    for c, vals, ok in res:
        print(f"{'✅' if ok else '⚠️ '} {c['id']}  {c['note']}")
        if not ok:
            print(f"      mong đợi : {c['want_value']!r}")
            print(f"      trả về   : {vals or 'KHÔNG CÓ'}")
        if args.verbose:
            print(f"      vì sao   : {c['why']}")

    print(f"\n{'=' * 64}")
    print(f"đã xử lý được : {n_ok}/{len(res)} case biên")
    print("(bộ này để theo dõi tiến độ, không phải cổng hồi quy)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

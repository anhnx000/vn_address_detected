"""A/B: thêm model NER làm nguồn ứng viên có cải thiện nhận diện không?

    python -m bench.ab_ner                        # trên bộ "khó"
    python -m bench.ab_ner -f build/benchmark500.json

Hai nhánh đo ở đây là ĐÚNG hai nhánh chạy thật trong sản phẩm:

    A. deploy.src.extractor.extract   -> endpoint /v1/extract
    B. deploy.src.ner.extract_hybrid  -> endpoint /v1/extract/hybrid

Trước đây file này tự cài lại một bản NER riêng (chỉ lọc danh mục, chưa có lọc
phả hệ, chỉ một lượt). Bản đó đã lạc hậu so với ``deploy/src/ner.py``, nên con
số A/B đo được không còn là con số của hàng thật. Giờ gọi thẳng module sản phẩm.

Chấm điểm nới lỏng theo đúng ưu tiên đã chốt: **nhận đúng địa chỉ quan trọng
hơn ranh giới ký tự**. Một đáp án coi là bắt được nếu hệ trả về chuỗi chứa nó
hoặc nằm trong nó (so sau khi bỏ dấu, bỏ hoa thường).
"""

import argparse
import time

from deploy.src import extractor as EA
from deploy.src import gazetteer as GZ
from deploy.src import ner as NER

import paths
from bench import scoring


def norm(s):
    return GZ.key(s or "")


def levels_hit(expected: str, got_values: list[str]):
    """Đếm số cấp trong đáp án được hệ bắt được.

    Chấm theo TỪNG CẤP chứ không so cả chuỗi: chỉ trả về được tên tỉnh mà tính
    là bắt trọn 'Quảng Hưng, Quảng Trạch, Quảng Bình' thì con số vô nghĩa.
    """
    parts = [p for p in expected.split(",") if p.strip()]
    blob = " | ".join(norm(g) for g in got_values if g)
    got = sum(1 for p in parts if norm(p) and norm(p) in blob)
    return got, len(parts)


def score(cases, fn):
    """Trả về (số cấp bắt được, tổng số cấp, số case bắt TRỌN, per_group, giây)."""
    t0 = time.perf_counter()
    per_group, lv_got, lv_tot, full = {}, 0, 0, 0
    for c in cases:
        got = [l["value"] for l in fn(c["chunks_original"])]
        g = c.get("group", "tất cả")
        per_group.setdefault(g, [0, 0, 0, 0])   # cấp bắt, cấp tổng, trọn, case
        for e in c["expected"]:
            a, b = levels_hit(e["value"], got)
            lv_got += a
            lv_tot += b
            full += a == b
            per_group[g][0] += a
            per_group[g][1] += b
            per_group[g][2] += a == b
            per_group[g][3] += 1
    return lv_got, lv_tot, full, per_group, time.perf_counter() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-f", "--file", default=paths.BENCHMARK_HARD)
    args = ap.parse_args()
    cases = scoring.load_cases(args.file)

    print(f"\n{'=' * 72}\nA/B trên {args.file} — {len(cases)} case\n{'=' * 72}")

    a = score(cases, lambda ch: EA.extract(ch)["locations"])
    print(f"\nA. Chỉ luật + danh mục : cấp {a[0]}/{a[1]} "
          f"({100 * a[0] / a[1]:.1f}%) · trọn {a[2]}/{len(cases)} "
          f"· {a[4] * 1000:.0f} ms")

    print("\n   nạp model NER...")
    tagger = NER.get_tagger()
    b = score(cases,
              lambda ch: NER.extract_hybrid(ch, tagger=tagger)["locations"])
    print(f"\nB. + NER (hybrid)      : cấp {b[0]}/{b[1]} "
          f"({100 * b[0] / b[1]:.1f}%) · trọn {b[2]}/{len(cases)} "
          f"· {b[4] * 1000:.0f} ms ({b[4] / a[4]:.0f}× chậm hơn)")

    print(f"\n{'nhóm':<30} {'cấp A':>11} {'cấp B':>11} {'trọn A':>8}"
          f" {'trọn B':>8} {'chênh':>7}")
    print("-" * 82)
    for g in sorted(a[3]):
        ga, ta, fa, na = a[3][g]
        gb, tb, fb, nb = b[3].get(g, (0, ta, 0, na))
        print(f"{g:<30} {ga:>5}/{ta:<5} {gb:>5}/{tb:<5} {fa:>4}/{na:<3}"
              f" {fb:>4}/{nb:<3} {gb - ga:>+7}")
    print("-" * 82)
    print(f"{'TỔNG':<30} {a[0]:>5}/{a[1]:<5} {b[0]:>5}/{b[1]:<5} "
          f"{a[2]:>4}/{len(cases):<3} {b[2]:>4}/{len(cases):<3} "
          f"{b[0] - a[0]:>+7}")


if __name__ == "__main__":
    main()

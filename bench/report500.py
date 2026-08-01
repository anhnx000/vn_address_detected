"""Chạy bộ 500 case, phân tích lỗi theo nhóm, tuỳ chọn xuất Excel.

    python -m bench.report500                          # bảng tóm tắt
    python -m bench.report500 -x build/bao_cao_500.xlsx
    python -m bench.report500 -f build/benchmark_messy.json

Bộ case sinh bằng ``python -m tools.make_benchmark500``.
"""

import argparse
import time
from collections import Counter, defaultdict
from dataclasses import dataclass

from deploy.src import extractor as EA

import paths
from bench import scoring


@dataclass
class CaseRun:
    """Một case đã chạy: input, output, kết quả so khớp, thời kỳ danh mục."""

    case: dict
    got: list
    result: scoring.CaseResult
    eras: list

    @property
    def verdict(self) -> str:
        return self.result.verdict


def run(cases) -> list[CaseRun]:
    """Chạy toàn bộ case, MỘT lượt trích xuất cho mỗi case.

    Bản cũ gọi ``extract()`` thêm hai lượt nữa (một để đếm ``admin_era`` trong
    bảng tóm tắt, một nữa cho mỗi dòng Excel), tức chạy tới 3× cùng một dữ liệu.
    ``admin_era`` chỉ có ở bản ghi đầy đủ nên nó bị mất sau ``slim()``; giữ lại
    ngay tại đây là đủ.
    """
    out = []
    for c in cases:
        locations = EA.extract(c["chunks_original"])["locations"]
        got = EA.slim(locations)
        eras = sorted({l["admin_era"] for l in locations if l.get("admin_era")})
        out.append(CaseRun(case=c, got=got,
                           result=scoring.compare(got, c["expected"]),
                           eras=eras))
    return out


def print_error_analysis(res: list[CaseRun], tally: scoring.Tally) -> list:
    """In phân tích các case sai, cắt theo từng chiều của bộ sinh."""
    bad = [r for r in res if r.verdict != "ĐÚNG"]
    if not bad:
        print("\nKhông có case nào sai.")
        return bad

    print(f"\n{'-' * 70}\nPHÂN TÍCH {len(bad)} CASE SAI\n{'-' * 70}")
    for label, fkey in [
        ("theo loại lỗi", lambda r: r.verdict),
        ("theo thời kỳ hành chính", lambda r: r.case["era"]),
        ("theo cấp huyện", lambda r: r.case["district_type"]),
        ("theo cấp xã", lambda r: r.case["ward_type"]),
        ("theo kiểu gõ", lambda r: r.case.get("style", "chuẩn")),
        ("theo tỉnh (10 nhiều nhất)", lambda r: r.case["province_full"]),
    ]:
        cnt, tot = Counter(fkey(r) for r in bad), Counter(fkey(r) for r in res)
        print(f"\n  {label}:")
        for k, v in cnt.most_common(10):
            print(f"    {k:<34} {v:>4}/{tot[k]:<4} sai ({100 * v / tot[k]:.0f}%)")

    if tally.bad_fields:
        print(f"\n  trường bị lệch: {tally.bad_fields}")

    print(f"\n  {min(12, len(bad))} ví dụ đầu tiên:")
    for r in bad[:12]:
        exp = r.case["expected"][0]
        print(f"\n    [{r.case['id']}] {r.verdict} — {r.case['province_full']}")
        print(f"      đáp án : {exp['value']!r}")
        print(f"      trả về : {[g['value'] for g in r.got] or 'KHÔNG CÓ'}")
        for _, f, e, g in r.result.diffs[:3]:
            print(f"      lệch {f}: {e!r} -> {g!r}")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-f", "--file", default=paths.BENCHMARK_500)
    ap.add_argument("-x", "--excel", help="đường dẫn file .xlsx muốn xuất")
    args = ap.parse_args()

    cases = scoring.load_cases(args.file)
    n_chars = sum(len(ch) for c in cases for ch in c["chunks_original"])

    t0 = time.perf_counter()
    res = run(cases)
    elapsed = time.perf_counter() - t0

    tally = scoring.Tally()
    for r in res:
        tally.add(r.result)
    verdicts = Counter(r.verdict for r in res)
    n_ok = verdicts["ĐÚNG"]

    print(f"\n{'=' * 70}")
    print(f"{len(cases)} CASE BENCHMARK — {n_chars:,} ký tự")
    print(f"{'=' * 70}")
    print(f"case đúng hoàn toàn : {n_ok}/{len(cases)} "
          f"({100 * n_ok / len(cases):.1f}%)")
    prec, rec, f1 = tally.prf
    print(f"span                : TP={tally.tp} FP={tally.fp} FN={tally.fn}  "
          f"P={prec:.4f} R={rec:.4f} F1={f1:.4f}")
    print(f"thời gian           : {elapsed * 1000:.0f} ms cho cả "
          f"{len(cases)} case ({elapsed * 1000 / len(cases):.3f} ms/case, "
          f"{n_chars / elapsed:,.0f} ký tự/giây)")
    print(f"phân loại           : {dict(verdicts)}")

    # Việt Nam bỏ cấp quận/huyện từ 1/7/2025 — tài liệu thật lẫn cả hai thời kỳ
    print(f"\n{'theo thời kỳ hành chính':<26} {'đúng':>10} {'tỉ lệ':>8}")
    by_era = defaultdict(lambda: [0, 0])
    for r in res:
        by_era[r.case["era"]][1] += 1
        by_era[r.case["era"]][0] += r.verdict == "ĐÚNG"
    for era, (ok, tot) in sorted(by_era.items()):
        print(f"  {era:<24} {ok:>5}/{tot:<4} {100 * ok / tot:>7.1f}%")
    print(f"  danh mục khớp: "
          f"{dict(Counter(e for r in res for e in r.eras))}")

    bad = print_error_analysis(res, tally)

    if args.excel:
        export(cases, res, args.excel, verdicts, tally.prf, elapsed, n_chars)
    return 0 if not bad else 1


def export(cases, res: list[CaseRun], path, verdicts, prf, elapsed, n_chars):
    """Xuất workbook 3 sheet: từng case, tổng hợp, phân tích lỗi."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from deploy.src import report as RP

    wb = Workbook()
    wb.remove(wb.active)

    # --- sheet kết quả từng case
    ws = wb.create_sheet(f"{len(cases)} case")
    RP.header(ws,
              ["Mã", "Kết quả", "Thời kỳ hành chính", "Danh mục khớp",
               "Tỉnh / Thành phố", "Cấp huyện", "Cấp xã", "Số chunk",
               "Đáp án", "Hệ thống trả về", "Lệch ở đâu"],
              [8, 14, 20, 15, 24, 20, 12, 18, 44, 44, 38])
    ws.freeze_panes = "C2"
    r = 1
    for cr in res:
        r += 1
        detail = "; ".join(f"{f}: {e!r} → {g!r}"
                           for _, f, e, g in cr.result.diffs[:3])
        if cr.result.missing:
            detail = detail or "không tìm thấy địa chỉ nào"
        vals = [cr.case["id"], cr.verdict, cr.case["era"],
                " + ".join(cr.eras) or "—", cr.case["province_full"],
                cr.case["district_type"], cr.case["ward_type"],
                cr.case["n_chunks"],
                " | ".join(e["value"] for e in cr.case["expected"]),
                " | ".join(g["value"] for g in cr.got) or "(không có)", detail]
        for col, val in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=col, value=val)
            cell.border = RP.BORDER
            cell.alignment = Alignment(vertical="top",
                                       wrap_text=col in (9, 10, 11))
        ws.cell(row=r, column=2).fill = PatternFill(
            "solid", fgColor="C6EFCE" if cr.verdict == "ĐÚNG" else "FFC7CE")
        ws.cell(row=r, column=4).fill = PatternFill(
            "solid",
            fgColor="D9E1F2" if "from_2025" in " ".join(cr.eras) else "FFF2CC")
        ws.row_dimensions[r].height = 30
    ws.auto_filter.ref = f"A1:K{r}"

    # --- sheet tổng hợp
    s = wb.create_sheet("Tổng hợp", 0)
    s.column_dimensions["A"].width = 34
    s.column_dimensions["B"].width = 30
    s["A1"] = f"BÁO CÁO {len(cases)} TEST CASE ĐỊA CHỈ"
    s["A1"].font = Font(bold=True, size=15)
    n_ok = verdicts["ĐÚNG"]
    rows = [
        ("Số case", len(cases)),
        ("Số đoạn văn bản", sum(len(c["chunks_original"]) for c in cases)),
        ("Số ký tự", f"{n_chars:,}"),
        # bỏ "(không có)" của các case cố tình không chứa địa chỉ
        ("Phủ tỉnh thành",
         f"{len({c['province_full'] for c in cases} - {'(không có)'})}/63"),
        ("Case đúng hoàn toàn",
         f"{n_ok}/{len(cases)} ({100 * n_ok / len(cases):.1f}%)"),
        ("Precision", f"{prf[0]:.4f}"),
        ("Recall", f"{prf[1]:.4f}"),
        ("F1", f"{prf[2]:.4f}"),
        ("Thời gian toàn bộ", f"{elapsed * 1000:.0f} ms"),
        ("Tốc độ", f"{n_chars / elapsed:,.0f} ký tự/giây"),
    ]
    for era, tot in sorted(Counter(c["era"] for c in cases).items()):
        ok = sum(1 for cr in res
                 if cr.case["era"] == era and cr.verdict == "ĐÚNG")
        rows.append((f"  — {era}", f"{ok}/{tot} đúng"))
    rr = 2
    for k, v in rows:
        rr += 1
        s.cell(row=rr, column=1, value=k).font = Font(bold=True)
        cell = s.cell(row=rr, column=2, value=v)
        if k == "Case đúng hoàn toàn":
            cell.fill = PatternFill(
                "solid", fgColor="C6EFCE" if n_ok == len(cases) else "FFEB9C")
    rr += 2
    s.cell(row=rr, column=1,
           value="Nguồn dữ liệu").font = Font(bold=True, size=12)
    for note in [
        "Bộ ba phường/quận/tỉnh lấy từ danh mục hành chính nhà nước "
        "(vietnamadminunits, bảng admin_units_legacy, 10.040 bản ghi, 63 tỉnh) "
        "— là đơn vị CÓ THẬT, không sinh ngẫu nhiên.",
        "Tên đường gom từ các bài báo về đặt tên đường ở Việt Nam "
        "(Tuổi Trẻ, VTV, Người Đô Thị, Tạp chí Kinh tế Sài Gòn).",
        "Khung văn bản mô phỏng đúng dạng input thật: 1 bản tin tiếng Anh, "
        "1 trang chi tiết tiếng Việt, 1 wiki tiếng Anh, 1 phụ đề YouTube.",
        "Đáp án sinh kèm bằng cách định vị lại chuỗi trong chunk, nên "
        "chunk[start:end] == value luôn đúng.",
    ]:
        rr += 1
        s.cell(row=rr, column=1, value="• " + note).alignment = Alignment(
            wrap_text=True, vertical="top")
        s.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=4)
        s.row_dimensions[rr].height = 34

    # --- sheet phân tích lỗi theo nhóm
    bad = [cr for cr in res if cr.verdict != "ĐÚNG"]
    a = wb.create_sheet("Phân tích lỗi")
    RP.header(a, ["Nhóm", "Giá trị", "Số case sai", "Tổng case", "Tỉ lệ sai"],
              [26, 36, 14, 12, 12])
    ar = 1
    for label, fkey in [
        ("Loại lỗi", lambda cr: cr.verdict),
        ("Thời kỳ hành chính", lambda cr: cr.case["era"]),
        ("Cấp huyện", lambda cr: cr.case["district_type"]),
        ("Cấp xã", lambda cr: cr.case["ward_type"]),
        ("Số chunk", lambda cr: cr.case["n_chunks"]),
        ("Tỉnh / Thành phố", lambda cr: cr.case["province_full"]),
    ]:
        cnt, tot = Counter(fkey(x) for x in bad), Counter(fkey(x) for x in res)
        for k, v in cnt.most_common():
            ar += 1
            for col, val in enumerate(
                    [label, k, v, tot[k], f"{100 * v / tot[k]:.0f}%"], start=1):
                a.cell(row=ar, column=col, value=val).border = RP.BORDER
    if ar == 1:
        a.cell(row=2, column=1, value="Không có case nào sai.")
    else:
        a.auto_filter.ref = f"A1:E{ar}"

    wb.save(path)
    print(f"\n-> {path}")


if __name__ == "__main__":
    raise SystemExit(main())

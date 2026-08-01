"""Sinh 500 tài liệu benchmark ĐA DẠNG, phủ toàn bộ tỉnh thành.

    python -m tools.make_benchmark500

Khác bản trước ở chỗ nào
------------------------
Bản trước dùng đúng 4 câu lặp lại 500 lần, nên F1 = 1.000 chỉ chứng minh hệ
thống khớp được 4 câu đó chứ không nói gì về dữ liệu thật. Bản này rút câu từ
`templates.py` (hơn 50 mẫu thuộc nhiều thể loại), số chunk mỗi tài liệu thay
đổi, vị trí địa chỉ trong chunk thay đổi, và có cả tài liệu KHÔNG chứa địa chỉ
nào để đo cả lỗi nhận nhầm.

Nguồn dữ liệu
-------------
* Bộ ba phường/quận/tỉnh: danh mục hành chính nhà nước đóng gói trong
  `vietnamadminunits` — bảng `admin_units_legacy` (10.040 bản ghi, 63 tỉnh,
  trước 1/7/2025) và `admin_units` (3.321 bản ghi, 34 tỉnh, sau sáp nhập).
  Đơn vị CÓ THẬT, nên đáp án đúng theo định nghĩa.
* Tên đường: gom từ bài báo về cách đặt tên đường ở Việt Nam (Tuổi Trẻ, VTV,
  Người Đô Thị, Tạp chí Kinh tế Sài Gòn).
* Văn phong: mô phỏng tin rao vặt nhà đất, thông báo chuyển trụ sở, tin tuyển
  dụng, danh bạ cơ quan, bản tin địa phương, review, diễn đàn, phụ đề YouTube.

Đáp án sinh bằng cách định vị lại chuỗi trong chunk, và bắt buộc chuỗi đó chỉ
xuất hiện ĐÚNG MỘT LẦN trong chunk để ranh giới span không mơ hồ.
"""

import argparse
import json
from pathlib import Path
import random
from collections import Counter

from vietnamadminunits.database import query

from tools import templates as T

DIACRITIC_PROVINCES = {"Thành phố Hồ Chí Minh": "TP.HCM",
                       "Thành phố Hà Nội": "TP. Hà Nội",
                       "Thành phố Đà Nẵng": "TP. Đà Nẵng"}

_TYPES = ("Thành phố", "Thị trấn", "Thị xã", "Đặc khu", "Phường", "Xã",
          "Quận", "Huyện", "Tỉnh")


def lower_type(s: str) -> str:
    """'Thị xã Mường Lay' -> 'thị xã Mường Lay'.

    Hạ cả cụm tiền tố và so khớp không phân biệt hoa thường: danh mục nhà nước
    có chỗ ghi 'Thị Xã Mường Lay' (X hoa) trong khi 60 thị xã khác thì không.
    """
    for p in _TYPES:
        if s[:len(p) + 1].lower() == (p + " ").lower():
            return p.lower() + s[len(p):]
    return s


def province_surface(row, rnd) -> str:
    """Cách một bài viết thật hay ghi tên tỉnh."""
    full, short = row["province"], row["provinceShort"]
    r = rnd.random()
    if r < 0.35:
        return lower_type(full)            # "thành phố Hà Nội" / "tỉnh Lào Cai"
    if r < 0.65:
        return short                        # "Hà Nội"
    if r < 0.75 and full in DIACRITIC_PROVINCES:
        return DIACRITIC_PROVINCES[full]    # "TP.HCM"
    return full                             # "Thành phố Hà Nội"


def admin_string(row, rnd):
    ward = lower_type(row["ward"])
    district = lower_type(row["district"]) if row.get("district") else None
    province = province_surface(row, rnd)
    value = ", ".join(x for x in (ward, district, province) if x)
    return value, ward, district, province


def admin_string_en(row):
    """Dạng hậu tố tiếng Anh: 'Dien Bien Ward, Ba Dinh District, Hanoi'."""
    import unicodedata

    def unaccent(s):
        s = s.replace("đ", "d").replace("Đ", "D")
        return "".join(c for c in unicodedata.normalize("NFD", s)
                       if unicodedata.category(c) != "Mn")

    def strip_type(s):
        for p in _TYPES:
            if s[:len(p) + 1].lower() == (p + " ").lower():
                return s[len(p) + 1:]
        return s

    ward = unaccent(strip_type(row["ward"])) + " Ward"
    parts = [ward]
    if row.get("district"):
        parts.append(unaccent(strip_type(row["district"])) + " District")
    parts.append(unaccent(strip_type(row["province"])))
    return ", ".join(parts), parts[0], (parts[1] if len(parts) == 3 else None), parts[-1]


# ------------------------------------------------------------ sinh chunk


def fill(tpl, rnd, **kw):
    return tpl.format(
        price=rnd.choice([3, 5, 7, 12, 15, 20, 25, 40]),
        area=rnd.choice([45, 60, 80, 100, 120, 250, 500]),
        date=f"{rnd.randint(1, 28)}/{rnd.randint(1, 12)}",
        phone=f"0{rnd.randint(90, 98)}{rnd.randint(1000000, 9999999)}",
        food=rnd.choice(T.FOODS),
        topic=rnd.choice(T.TOPICS),
        issue=rnd.choice(T.ISSUES),
        proj=rnd.choice(T.PROJECTS),
        school=rnd.choice(T.SCHOOLS),
        q=f"{rnd.randint(1, 4)}/202{rnd.randint(5, 8)}",
        n=rnd.randint(1, 9),
        ts=rnd.randint(10, 95),
        **kw,
    )


def street_of(rnd):
    num = rnd.choice(["số 1", "số 12", "số 24", "số 58", "số 135", "số 720A",
                      "số 9", "số 100", "số 2A", "số 47"])
    return f"{num} đường {rnd.choice(T.STREETS)}"


def make_vi_chunk(rnd, admin):
    """Chunk tiếng Việt có chứa địa chỉ. Trả về (text, câu chứa địa chỉ)."""
    bucket = rnd.random()
    if bucket < 0.55:
        tpl = rnd.choice(T.VI_WITH_STREET)
        sent = fill(tpl, rnd, admin=admin, street=street_of(rnd),
                    place=rnd.choice(T.PLACES_VI))
    elif bucket < 0.9:
        tpl = rnd.choice(T.VI_NO_STREET)
        sent = fill(tpl, rnd, admin=admin, place=rnd.choice(T.PLACES_VI))
    else:
        tpl = rnd.choice(T.VI_LEAD)
        sent = fill(tpl, rnd, admin=admin, place=rnd.choice(T.PLACES_VI))

    # câu phụ trước/sau để địa chỉ không phải lúc nào cũng nằm đầu chunk
    extra = [
        "Thông tin được cập nhật lần gần nhất trong tuần này.",
        "Mọi thắc mắc xin liên hệ trong giờ hành chính.",
        "Bà con lưu ý theo dõi thông báo tiếp theo.",
        "Giờ mở cửa từ 8h00 đến 17h00 hằng ngày.",
        "Công trình gắn liền với nhiều sự kiện của địa phương.",
    ]
    lead = rnd.random() < 0.4
    parts = ([rnd.choice(extra)] if lead else []) + [sent]
    if rnd.random() < 0.5:
        parts.append(rnd.choice(extra))
    return "\n".join(parts)


def make_en_chunk(rnd, admin_en=None):
    if admin_en and rnd.random() < 0.5:
        return fill(rnd.choice(T.EN_WITH_ADMIN), rnd, admin_en=admin_en,
                    place_en=rnd.choice(T.PLACES_EN),
                    place=rnd.choice(T.PLACES_VI))
    return fill(rnd.choice(T.EN_NOISE), rnd,
                place_en=rnd.choice(T.PLACES_EN), place=rnd.choice(T.PLACES_VI))


def make_noise_chunk(rnd):
    return fill(rnd.choice(T.NOISE), rnd)


def tag(src, body):
    return f"**[SOURCE]** {src} : {body}"


# --------------------------------------------------------------- lấy mẫu


def sample(table, n, seed, fields):
    rows = query(f"SELECT {fields} FROM {table}")
    by_prov = {}
    for r in rows:
        by_prov.setdefault(r["province"], []).append(r)
    rnd = random.Random(seed)
    for v in by_prov.values():
        rnd.shuffle(v)
    picked, provs = [], sorted(by_prov)
    i = 0
    while len(picked) < n and i < n * 20:
        bucket = by_prov[provs[i % len(provs)]]
        if bucket:
            picked.append(bucket.pop())
        i += 1
    rnd.shuffle(picked)
    return picked[:n]


def sample_legacy(n, seed):
    return sample("admin_units_legacy", n, seed,
                  "province, district, ward, provinceShort, districtType, wardType")


def sample_2025(n, seed):
    return sample("admin_units", n, seed + 1,
                  "province, ward, provinceShort, wardType")


# ----------------------------------------------------------- ghép tài liệu


def build_case(idx, rnd, row, era, extra_row=None, empty=False):
    chunks, expected = [], []

    def add_address(r, src_pool=T.SOURCES_VI, use_en=False):
        if use_en:
            value, ward, district, province = admin_string_en(r)
            body = make_en_chunk(rnd, admin_en=value)
            src = rnd.choice(T.SOURCES_EN)
            if value not in body:      # template không chèn địa chỉ
                return False
        else:
            value, ward, district, province = admin_string(r, rnd)
            body = make_vi_chunk(rnd, value)
            src = rnd.choice(src_pool)
        text = tag(src, body)
        if text.count(value) != 1:     # phải duy nhất để span không mơ hồ
            return False
        chunks.append(text)
        start = text.index(value)
        expected.append({
            "ward": ward, "value": value, "status": "ok", "district": district,
            "province": province, "chunk_index": len(chunks) - 1,
            "start_position": start, "end_position": start + len(value),
        })
        return True

    n_noise_before = rnd.randint(0, 2)
    for _ in range(n_noise_before):
        pool = rnd.random()
        if pool < 0.5:
            chunks.append(tag(rnd.choice(T.SOURCES_EN), make_en_chunk(rnd)))
        else:
            chunks.append(tag(rnd.choice(T.SOURCES_NOISE), make_noise_chunk(rnd)))

    if not empty:
        use_en = rnd.random() < 0.12
        if not add_address(row, use_en=use_en):
            add_address(row)
        if extra_row is not None:
            chunks.append(tag("archive",
                              "Trước sáp nhập, địa chỉ được ghi khác."))
            add_address(extra_row)

    for _ in range(rnd.randint(1, 3)):
        pool = rnd.random()
        if pool < 0.45:
            chunks.append(tag(rnd.choice(T.SOURCES_EN), make_en_chunk(rnd)))
        else:
            chunks.append(tag(rnd.choice(T.SOURCES_NOISE), make_noise_chunk(rnd)))

    rnd.shuffle(chunks)
    # xáo trộn xong phải đánh lại chunk_index và vị trí
    for e in expected:
        for ci, ch in enumerate(chunks):
            if e["value"] in ch and ch.count(e["value"]) == 1:
                e["chunk_index"] = ci
                e["start_position"] = ch.index(e["value"])
                e["end_position"] = e["start_position"] + len(e["value"])
                break
    expected.sort(key=lambda e: (e["chunk_index"], e["start_position"]))

    return {
        "id": f"B{idx + 1:03d}",
        "era": ("trộn cũ + mới" if extra_row is not None else
                "không có địa chỉ" if empty else
                "trước sáp nhập" if era == "legacy" else "sau sáp nhập 2025"),
        "province_full": row["province"] if not empty else "(không có)",
        "district_type": row.get("districtType") or "(không còn cấp huyện)",
        "ward_type": row.get("wardType") or "(không có)",
        "n_chunks": len(chunks),
        "chunks_original": chunks,
        "expected": expected,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=500)
    ap.add_argument("-o", "--output", default="build/benchmark500.json")
    ap.add_argument("--seed", type=int, default=20260730)
    ap.add_argument("--pct-2025", type=float, default=0.30)
    ap.add_argument("--pct-mixed", type=float, default=0.10)
    ap.add_argument("--pct-empty", type=float, default=0.05)
    args = ap.parse_args()

    rnd = random.Random(args.seed)
    n_empty = int(args.n * args.pct_empty)
    n_new = int(args.n * args.pct_2025)
    n_mix = int(args.n * args.pct_mixed)
    n_old = args.n - n_new - n_mix - n_empty

    old = sample_legacy(n_old + n_mix, args.seed)
    new = sample_2025(n_new + n_mix, args.seed)

    cases = []
    for i in range(n_old):
        cases.append(build_case(len(cases), rnd, old[i], "legacy"))
    for j in range(n_new):
        cases.append(build_case(len(cases), rnd, new[j], "from_2025"))
    for k in range(n_mix):
        cases.append(build_case(len(cases), rnd, new[n_new + k], "from_2025",
                                extra_row=old[n_old + k]))
    for m in range(n_empty):
        cases.append(build_case(len(cases), rnd, old[m], "legacy", empty=True))

    rnd.shuffle(cases)
    for i, c in enumerate(cases):
        c["id"] = f"B{i + 1:03d}"

    for c in cases:
        for e in c["expected"]:
            got = c["chunks_original"][e["chunk_index"]][
                e["start_position"]:e["end_position"]]
            assert got == e["value"], (c["id"], got, e["value"])

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(cases, f, ensure_ascii=False, indent=1)

    n_chunks = sum(len(c["chunks_original"]) for c in cases)
    uniq = len({ch for c in cases for ch in c["chunks_original"]})
    print(f"-> {args.output}")
    print(f"   {len(cases)} tài liệu, {n_chunks} chunk "
          f"({uniq} chunk khác nhau = {100*uniq/n_chunks:.0f}% không trùng)")
    print(f"   {sum(len(c['expected']) for c in cases)} địa chỉ cần tìm")
    print(f"   {sum(len(ch) for c in cases for ch in c['chunks_original']):,} ký tự")
    print(f"   số chunk/tài liệu: {dict(sorted(Counter(c['n_chunks'] for c in cases).items()))}")
    print(f"   thời kỳ: {dict(Counter(c['era'] for c in cases))}")


if __name__ == "__main__":
    main()

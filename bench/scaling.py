"""Sinh input nhiều source giống định dạng thật, rồi đo thời gian theo quy mô.

    python -m bench.scaling                 # bảng scaling (nhánh luật)
    python -m bench.scaling --with-ner      # kèm cột nhánh hybrid
    python -m bench.scaling --dump 16       # xuất 1 input 16 source để xem

Địa chỉ trong LANDMARKS lấy từ nguồn thật trên internet (wikipedia tiếng Việt,
trang du lịch địa phương, cổng thông tin tỉnh) — xem README để biết nguồn.
"""

import argparse
import json
from pathlib import Path
import time

from vnaddress import ner as NER
from vnaddress.extractor import benchmark, extract


# (tên VI, tên EN, đường, phường, quận/huyện/TP, tỉnh, mô tả EN)
LANDMARKS = [
    ("Nhà Quốc hội Việt Nam", "National Assembly Building",
     "số 1 đường Độc Lập", "phường Điện Biên", "quận Ba Đình", "Hà Nội",
     "a public building on Ba Dinh Square across from the Ho Chi Minh Mausoleum"),
    ("Đền Ngọc Sơn", "Ngoc Son Temple",
     "đường Đinh Tiên Hoàng", "phường Hàng Trống", "quận Hoàn Kiếm", "Hà Nội",
     "a temple on Jade Island reached by the red-painted The Huc Bridge"),
    ("Văn Miếu - Quốc Tử Giám", "Temple of Literature",
     "số 58 phố Quốc Tử Giám", "phường Văn Miếu", "quận Đống Đa", "Hà Nội",
     "a temple of Confucius hosting Vietnam's first national university"),
    ("Bảo tàng Hồ Chí Minh", "Ho Chi Minh Museum",
     "số 19 phố Ngọc Hà", "phường Đội Cấn", "quận Ba Đình", "thành phố Hà Nội",
     "a museum behind the Ho Chi Minh Mausoleum next to Bach Thao park"),
    ("Bảo tàng Hà Nội", "Hanoi Museum",
     "đường Phạm Hùng", "phường Mễ Trì", "quận Nam Từ Liêm", "Hà Nội",
     "an inverted-pyramid museum about 7 km from the city centre"),
    ("Chợ Bến Thành", "Ben Thanh Market",
     "số 1 đường Lê Lợi", "phường Bến Thành", "Quận 1", "Thành phố Hồ Chí Minh",
     "one of the earliest surviving structures in Saigon"),
    ("Dinh Độc Lập", "Independence Palace",
     "số 135 Nam Kỳ Khởi Nghĩa", "phường Bến Nghé", "Quận 1", "TP.HCM",
     "the home and workplace of the President of South Vietnam"),
    ("Landmark 81", "Landmark 81",
     "số 720A Điện Biên Phủ", "phường 22", "quận Bình Thạnh",
     "Thành phố Hồ Chí Minh",
     "a super-tall skyscraper, the tallest building in Vietnam at 461.2 m"),
    ("Sân bay Tân Sơn Nhất", "Tan Son Nhat International Airport",
     "đường Trường Sơn", "phường 2", "quận Tân Bình", "Thành phố Hồ Chí Minh",
     "Vietnam's busiest airport, serving over 40 million passengers a year"),
    ("Ga Sài Gòn", "Saigon Railway Station",
     "số 1 Nguyễn Thông", "phường 9", "quận 3", "Thành phố Hồ Chí Minh",
     "the southern terminus of the North-South Railway"),
    ("Bảo tàng Đà Nẵng", "Da Nang Museum",
     "số 24 Trần Phú", "phường Thạch Thang", "quận Hải Châu", "Đà Nẵng",
     "a museum in a restored French colonial building"),
    ("Khu du lịch Bà Nà Hills", "Sun World Ba Na Hills",
     "đường Bà Nà", "xã Hòa Phú", "huyện Hòa Vang", "Đà Nẵng",
     "a resort and theme park famous for the Golden Bridge"),
    ("Chùa Cầu", "Japanese Covered Bridge",
     "đường Nguyễn Thị Minh Khai", "phường Minh An", "thành phố Hội An",
     "tỉnh Quảng Nam",
     "the iconic landmark of Hoi An Ancient Town, a UNESCO World Heritage site"),
    ("Bến tàu du lịch Hạ Long", "Ha Long international cruise port",
     "đường Hạ Long", "phường Bãi Cháy", "thành phố Hạ Long",
     "tỉnh Quảng Ninh",
     "the gateway to a bay of thousands of limestone karsts and isles"),
    ("Nhà thờ đá Sa Pa", "Sa Pa stone church",
     "đường Hàm Rồng", "phường Sa Pa", "thị xã Sa Pa", "tỉnh Lào Cai",
     "a church built by the French in 1895"),
    ("Chợ Đà Lạt", "Da Lat Market",
     "đường Nguyễn Thị Minh Khai", "phường 1", "thành phố Đà Lạt",
     "tỉnh Lâm Đồng",
     "the commercial heart of the city, lively after dark"),
    ("Bến Ninh Kiều", "Ninh Kieu Wharf",
     "đường Hai Bà Trưng", "phường Tân An", "quận Ninh Kiều",
     "thành phố Cần Thơ",
     "the best-known public space in Can Tho, on the Hau River"),
    ("Khu du lịch núi Bà Đen", "Ba Den Mountain",
     "đường Bời Lời", "phường Ninh Sơn", "thành phố Tây Ninh", "tỉnh Tây Ninh",
     "at 986 m the highest peak in southern Vietnam, served by a cable car"),
    ("Tháp Bà Ponagar", "Po Nagar Cham Towers",
     "số 61 đường Hai Tháng Tư", "phường Vĩnh Phước", "thành phố Nha Trang",
     "tỉnh Khánh Hòa",
     "a Cham temple complex on Cu Lao hill above the Cai River"),
    ("Bạch Dinh", "White Villa",
     "số 4 đường Trần Phú", "phường 1", "thành phố Vũng Tàu",
     "tỉnh Bà Rịa - Vũng Tàu",
     "a French colonial villa on the slope of Big Mountain"),
    ("Chùa Bái Đính", "Bai Dinh Pagoda",
     "đường Tràng An", "xã Gia Sinh", "huyện Gia Viễn", "tỉnh Ninh Bình",
     "the largest pagoda complex in Vietnam, inside the Trang An landscape"),
    ("Nhà vườn An Hiên", "An Hien Garden House",
     "số 58 đường Nguyễn Phúc Nguyên", "phường Kim Long", "thành phố Huế",
     "tỉnh Thừa Thiên Huế",
     "a classic Hue garden house on the north bank of the Perfume River"),
]

# 4 kiểu source, đúng nhịp của input thật: 1 bản tin EN không có đơn vị hành
# chính, 1 trang chi tiết VI có địa chỉ đầy đủ, 1 wiki EN chỉ nhắc tỉnh, 1
# phụ đề youtube toàn nhiễu.
TEMPLATES = [
    ("news", lambda l: (
        f"The {l[1]} will open its doors to visitors this week. "
        f"Opening hours are from 8:30 am to 4:30 pm, and parking is not "
        f"allowed inside the premises."
    )),
    ("mia", lambda l: (
        f"{l[0]} tọa lạc tại {l[2]}, {l[3]}, {l[4]}, {l[5]}.\n"
        f"Nằm giữa khu trung tâm, công trình gắn liền với nhiều sự kiện lịch "
        f"sử quan trọng.\nGiá vé tham quan là 50.000 đồng/người với khách "
        f"trong nước, mở cửa từ 8h00 đến 17h00 hằng ngày."
    )),
    ("wiki", lambda l: (
        f"The **{l[1]}** (Vietnamese: *{l[0]}*) is {l[6]}. "
        f"It is one of the most visited sites in the region."
    )),
    ("youtube", lambda l: (
        f" công  trình  này  xây  dựng  trong  5  năm  và  đưa\n"
        f"{{ts:{21 + len(l[0]) % 40}}} \n vào  sử  dụng  từ  rất  lâu."
    )),
]


def make_input(n_sources: int):
    """Sinh chunks_original với đúng n_sources chunk."""
    chunks = []
    i = 0
    while len(chunks) < n_sources:
        lm = LANDMARKS[(i // len(TEMPLATES)) % len(LANDMARKS)]
        name, body = TEMPLATES[i % len(TEMPLATES)]
        chunks.append(f"**[SOURCE]** {name} : {body(lm)}")
        i += 1
    return chunks


def fmt(n):
    return f"{n:,}".replace(",", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="1,2,4,8,16,32,64,128,256,512")
    ap.add_argument("--repeat", type=int, default=20)
    ap.add_argument("--with-ner", action="store_true")
    ap.add_argument("--dump", type=int, metavar="N")
    ap.add_argument("--out", default="build/scaling_input.json")
    args = ap.parse_args()

    if args.dump:
        chunks = make_input(args.dump)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"chunks_original": chunks}, f, ensure_ascii=False, indent=2)
        print(f"-> {args.out} ({args.dump} source, "
              f"{sum(len(c) for c in chunks)} ký tự)")
        return

    sizes = [int(s) for s in args.sizes.split(",")]
    tagger = NER.get_tagger() if args.with_ner else None

    print(f"\n{'source':>7} {'ký tự':>9} {'địa chỉ':>8} │ "
          f"{'tổng ms':>9} {'ms/source':>10} {'ký tự/s':>12} │ "
          f"{'quét':>7} {'chuẩn hoá':>10} {'lọc':>7}"
          + f" │ {'+ngữ cảnh':>10}"
          + (f" │ {'hybrid ms':>10} {'chậm hơn':>9}" if tagger else ""))
    print("─" * (95 + (24 if tagger else 0)))

    for n in sizes:
        chunks = make_input(n)
        n_chars = sum(len(c) for c in chunks)
        n_loc = len(extract(chunks)["locations"])

        b = benchmark(chunks, infer_context=False, repeat=args.repeat)
        bi = benchmark(chunks, infer_context=True, repeat=args.repeat)

        row = (f"{n:>7} {fmt(n_chars):>9} {n_loc:>8} │ "
               f"{b['total_ms']:>9.3f} {b['ms_per_chunk']:>10.4f} "
               f"{fmt(b['chars_per_sec']):>12} │ "
               f"{b['stages_pct']['1. quét span']:>6.1f}% "
               f"{b['stages_pct']['3. chuẩn hoá (parse_address)']:>9.1f}% "
               f"{b['stages_pct']['4. lọc & dedup']:>6.1f}%"
               f" │ {bi['total_ms']:>10.3f}")

        if tagger:
            # đo đúng nhánh /v1/extract/hybrid. Truyền tagger cho
            # extract_with_trace chỉ điền trường chẩn đoán 'ner', KHÔNG đổi
            # locations — đo kiểu đó là đo một lượt forward bỏ đi.
            t0 = time.perf_counter()
            NER.extract_hybrid(chunks, tagger=tagger)
            ner_ms = (time.perf_counter() - t0) * 1000
            row += f" │ {ner_ms:>10.0f} {ner_ms / b['total_ms']:>8.0f}×"
        print(row)

    print("\nCột 'quét/chuẩn hoá/lọc' = % thời gian của bước đó trong tổng.")
    print("Cột '+ngữ cảnh' = tổng ms khi bật --infer-context.")
    if tagger:
        print(f"Nhánh hybrid chạy trên {tagger.device}, "
              f"đã trừ thời gian nạp model.")


if __name__ == "__main__":
    main()

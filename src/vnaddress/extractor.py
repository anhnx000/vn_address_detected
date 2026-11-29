"""Trích xuất địa chỉ từ chunk văn bản Việt/Anh -> JSON {"locations": [...]}.

Output là **span-faithful**: mỗi record trỏ về đúng một đoạn văn bản trong chunk
gốc, nên `chunk[start_position:end_position] == value` luôn đúng. Các trường
`ward/district/province` giữ nguyên văn cách viết trong nguồn ("TP.HCM",
"tỉnh Quảng Nam", "Quận 1"); dạng chuẩn hoá + mã hành chính + toạ độ nằm ở các
trường `*_norm` / `*_code`.

Pipeline:
    chunk gốc (KHÔNG làm sạch — để giữ offset)
      -> regex tiền tố VI + hậu tố EN + gazetteer 63 tỉnh   # tìm span đơn vị hành chính
      -> gộp span liền kề  "phường X, quận Y, tỉnh Z"
      -> vietnamadminunits.parse_address()                  # chuẩn hoá + xác định status
      -> lọc cấp tài liệu + dedup
      -> locations

Tuỳ chọn `--infer-context` bật lại hành vi cũ: gán tên đường vào ngữ cảnh hành
chính của tài liệu (suy luận, không phải trích xuất).
"""

from __future__ import annotations

import argparse
import json
import re
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field

from vietnamadminunits import ParseMode, parse_address
from vietnamadminunits.parser import parser_legacy as PL

from . import gazetteer as GZ

# ---------------------------------------------------------------- gazetteer

PROVINCE_KEYS = {
    kw: key for key, v in PL.DICT_PROVINCE.items() for kw in v["provinceKeywords"]
}
DISTRICT_KEYS = {
    kw: key
    for key, v in PL.DICT_UNIQUE_DISTRICT_PROVINCE.items()
    for kw in v["districtKeywords"]
}


def strip_accents(text: str) -> str:
    """'Độc Lập' -> 'Doc Lap' (để so khớp bản EN không dấu)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def norm_key(text: str) -> str:
    """'Thành phố Hà Nội' / 'Hanoi' -> 'thanhphohanoi' / 'hanoi'."""
    return re.sub(r"[^a-z0-9]", "", strip_accents(text).lower())


def has_accents(text: str) -> bool:
    return strip_accents(text) != text


# ------------------------------------------------------------------ regex

# Lớp ký tự HOA tiếng Việt. Không viết tay dải "À-Ỹ": U+00C0..U+1EF8 chứa cả
# chữ thường có dấu ("ớ", "ề"), nên regex sẽ khớp giữa từ và nuốt nhầm span.
_VN_UPPER = "".join(
    c for c in map(chr, [*range(0x41, 0x5B), *range(0xC0, 0x180),
                         *range(0x1A0, 0x1B0), *range(0x1EA0, 0x1EFA)])
    if c.isupper()
)
_UP = f"[{re.escape(_VN_UPPER)}]"

# Tên riêng: chuỗi các từ viết hoa chữ cái đầu. KHÔNG dùng cờ re.I ở đây —
# nếu không "quan trọng nhất" sẽ khớp thành "quận <Trọng>".
_NAME = rf"{_UP}[^\s,.;()*|]*(?:\s+(?:{_UP}[^\s,.;()*|]*|\d+))*"

# Chấp nhận cả kiểu title case ("Thị Xã Sa Pa", "Thành Phố Hà Nội") — nguồn
# tin và cả danh mục nhà nước đều có chỗ viết như vậy.
# "Đặc khu" là cấp xã mới có từ 1/7/2025 (13 đơn vị: Lý Sơn, Côn Đảo, Phú Quốc...)
_P_WARD = r"(?:[Pp]hường|[Xx]ã|[Tt]hị\s+[Tt]rấn|[Đđ]ặc\s+[Kk]hu)"
_P_DIST = r"(?:[Qq]uận|[Hh]uyện|[Tt]hị\s+[Xx]ã)"
_P_CITY = r"(?:[Tt]hành\s+[Pp]hố|TP\.|Tp\.|[Tt]p\.)"   # tỉnh HOẶC huyện
_P_PROV = r"(?:[Tt]ỉnh)"

# thứ tự quan trọng: span dài hơn được ưu tiên khi trùng vị trí
SPAN_PATTERNS = [
    # "Thị trấn Nông trường Phong Hải" — 7 đơn vị hành chính có thật mang mẫu
    # tên này, chữ "trường" viết thường nằm giữa nên _NAME thường sẽ dừng sớm.
    # Chỉ nhận đúng cụm "Nông trường", KHÔNG nới _NAME cho mọi từ thường:
    # làm thế thì "quận Ba Đình và Hoàn Kiếm" sẽ bị nuốt thành một tên.
    ("ward", re.compile(rf"\b{_P_WARD}\s+Nông trường\s+{_NAME}")),
    ("ward", re.compile(rf"\b{_P_WARD}\s+(?:{_NAME}|\d+)")),
    ("district", re.compile(rf"\b{_P_DIST}\s+(?:{_NAME}|\d+)")),
    ("province", re.compile(rf"\b{_P_PROV}\s+{_NAME}")),
    ("city", re.compile(rf"\b{_P_CITY}\s*{_NAME}")),
    # phường/quận đánh số viết theo lối Anh: "4 Ward", "1 District"
    ("ward", re.compile(rf"\b(?:{_NAME}|\d+)\s+Ward\b")),
    ("district", re.compile(rf"\b(?:{_NAME}|\d+)\s+District\b")),
    ("province", re.compile(rf"\b{_NAME}\s+(?:Province|City)\b")),
]

# tên đường, chỉ dùng cho --infer-context
STREET_PATTERNS = [
    re.compile(rf"\b(?:[Ss]ố\s*\d+[A-Za-z]?\s+)?(?:[Đđ]ường|[Pp]hố|[Nn]gõ|[Hh]ẻm)\s+{_NAME}"),
    re.compile(rf"\b(?:\d+[A-Za-z]?\s+)?{_NAME}\s+(?:Street|Road|Avenue|Boulevard|Lane)\b"),
]

_NAME_RE = re.compile(_NAME)
# Khoảng cách cho phép giữa hai cấp khi gộp cụm: dấu phân cách, và tối đa một
# chú thích trong ngoặc ("phường Điện Biên (cũ), quận Ba Đình"). KHÔNG cho phép
# chữ tự do ngoài ngoặc, nếu không "Quận 1 và phường 22" sẽ bị gộp làm một.
_GAP_RE = re.compile(r"[\s,\-–—]*(?:\([^)]{0,24}\)[\s,]*)?[\s,\-–—]*")
_STRIP_PREFIX = re.compile(rf"^(?:{_P_WARD}|{_P_DIST}|{_P_CITY}|{_P_PROV})\s*")
_STRIP_SUFFIX = re.compile(r"\s+(?:Ward|District|Province|City)$")


@dataclass
class SubSpan:
    start: int
    end: int
    kind: str          # ward | district | province
    text: str


# ------------------------------------------------------------ đo thời gian


@dataclass
class Stopwatch:
    """Cộng dồn thời gian theo từng bước. perf_counter vì time() quá thô."""

    stages: dict = field(default_factory=dict)

    @contextmanager
    def stage(self, name):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.stages[name] = self.stages.get(name, 0.0) + time.perf_counter() - t0

    def report(self, n_chunks, n_chars):
        total = sum(self.stages.values())
        return {
            "stages_ms": {k: round(v * 1000, 3) for k, v in self.stages.items()},
            "stages_pct": {
                k: round(100 * v / total, 1) if total else 0.0
                for k, v in self.stages.items()
            },
            "total_ms": round(total * 1000, 3),
            "n_chunks": n_chunks,
            "n_chars": n_chars,
            "ms_per_chunk": round(total * 1000 / n_chunks, 3) if n_chunks else 0.0,
            "chars_per_sec": round(n_chars / total) if total else 0,
        }


# --------------------------------------------------- tìm span trong chunk


def resolve_cities(subs):
    """Quyết định 'thành phố X' là cấp tỉnh hay cấp huyện, theo cả cụm.

    Không thể quyết định riêng lẻ: "thành phố Tây Ninh, tỉnh Tây Ninh" — tên
    trùng tỉnh nhưng ở đây là thành phố trực thuộc tỉnh.
    """
    kinds = {s.kind for s in subs}
    for s in subs:
        if s.kind != "city":
            continue
        name = _STRIP_PREFIX.sub("", s.text)
        if "province" in kinds:
            s.kind = "district"      # đã có "tỉnh X" -> đây là TP thuộc tỉnh
        elif "district" in kinds:
            s.kind = "province"      # đã có "quận/huyện" -> đây là TP trực thuộc TW
        else:
            s.kind = "province" if norm_key(name) in PROVINCE_KEYS else "district"
    return subs


_HYPHEN_CONT = re.compile(rf"\s*[-–—]\s*{_NAME}")
# ngay trước tên: từ chỉ đường phố -> tên đó là tên đường chứ không phải tỉnh
_STREET_BEFORE = re.compile(r"(?:[Đđ]ường|[Pp]hố|[Nn]gõ|[Hh]ẻm)\s+$")


def _extend_hyphen(s: SubSpan, text: str = "") -> SubSpan:
    """Nối tên có gạch nối: 'tỉnh Bà Rịa' + ' - Vũng Tàu'.

    Chỉ nối khi tên sau khi nối tra được trong danh mục, nếu không
    "quận Ba Đình - Hà Nội" sẽ bị gộp thành một tên duy nhất.
    """
    if s.kind == "ward":
        return s
    m = _HYPHEN_CONT.match(text, s.end)
    if not m:
        return s
    merged = text[s.start:m.end()]
    k = norm_key(_STRIP_PREFIX.sub("", merged))
    if k in PROVINCE_KEYS or k in DISTRICT_KEYS:
        return SubSpan(s.start, m.end(), s.kind, merged)
    return s


def gazetteer_subspans(text: str):
    """Khớp lỏng rồi tra danh mục xác nhận.

    Bắt được các dạng mà luật viết hoa bỏ sót: không dấu ("quan Ba Dinh"),
    viết thường toàn bộ, viết tắt ("Q. Ba Đình"). Danh mục đóng vai trò bộ
    lọc: "quan trọng nhất" -> "trong"/"trongnhat" không phải tên quận nào nên
    bị loại, nên không cần ràng buộc viết hoa nữa.
    """
    flat = GZ.fold(text)          # cùng độ dài -> offset không đổi
    out = []
    for m in GZ.PREFIX_RE.finditer(flat):
        level = m.lastgroup
        end, hits = GZ.match_after_prefix(flat, m.end(), level)
        if not hits:
            continue
        kind = hits[0][0] if level == "city" else level
        out.append(SubSpan(m.start(), end, kind, text[m.start():end]))

    # Hậu tố tiếng Anh, mọi kiểu hoa thường: "Dien Bien Ward", "BACH DANG WARD"
    for m in GZ.SUFFIX_RE.finditer(flat):
        level = m.lastgroup
        start, hits = GZ.match_before_suffix(flat, m.start(), level)
        if hits:
            out.append(SubSpan(start, m.end(), level, text[start:m.end()]))

    # Tên tỉnh TRẦN viết thường: "... quận ba đình, hà nội."
    # Chỉ nhận cụm từ 2 từ trở lên — nếu nhận cả 1 từ thì "hoa huệ" sẽ khớp
    # tỉnh Huế, "bến tre" trong "cây tre" v.v.
    for m in GZ.NAME_TOKEN.finditer(flat):
        if any(s.start <= m.start() < s.end for s in out):
            continue
        if _STREET_BEFORE.search(text[:m.start()]):
            continue
        # Tên tỉnh một từ ("huế") chỉ nhận khi đứng ngay sau một cấp khác —
        # ngoài ngữ cảnh đó, "hoa huệ" cũng fold thành "hue".
        after_unit = any(0 <= m.start() - s.end <= 3 for s in out)
        toks = GZ.next_tokens(flat, m.start(), limit=4)
        name, best = "", None
        for tok, tok_end in toks:
            name += tok
            if (len(name) > len(tok) or after_unit) and GZ.lookup("province", name):
                best = tok_end
        if best:
            out.append(SubSpan(m.start(), best, "province",
                               text[m.start():best]))
    return out


def fuzzy_subspans(text: str, found):
    """Vớt các đơn vị gõ SAI CHÍNH TẢ mà tra chính xác không ra.

    Chỉ nhận khi tên gần đúng đó ghép được theo quan hệ phường-quận-tỉnh với
    một đơn vị đã nhận ở gần. Không có ràng buộc này thì khớp mờ quá lỏng:
    'Ba Đìnhh' cho ra 26 ứng viên cách nhau đúng một ký tự.
    """
    flat = GZ.fold(text)
    anchors = []
    for s in found:
        if s.kind not in ("ward", "district", "province"):
            continue
        hits = GZ.lookup(s.kind, GZ._TYPE_WORD.sub("", flat[s.start:s.end]))
        if hits:
            anchors.append((s.start, s.end, s.kind, hits))
    if not anchors:
        return []

    out = []
    for m in GZ.PREFIX_RE.finditer(flat):
        if any(s.start <= m.start() < s.end for s in found):
            continue
        levels = (("province", "district") if m.lastgroup == "city"
                  else (m.lastgroup,))
        name, end_at = "", None
        for tok, tok_end in GZ.next_tokens(flat, m.end(), limit=4):
            name += tok
            for level in levels:
                cands = GZ.fuzzy_lookup(level, name)
                if not cands:
                    continue
                near = [(lv, h) for a_st, a_en, lv, h in anchors
                        if abs(a_st - tok_end) <= 60 or abs(m.start() - a_en) <= 60]
                if GZ.links(cands, level, near):
                    end_at = (tok_end, level)
        if end_at:
            out.append(SubSpan(m.start(), end_at[0], end_at[1],
                               text[m.start():end_at[0]]))
    return out


def find_subspans(text: str):
    """Mọi cụm đơn vị hành chính đơn lẻ trong text, đã bỏ span lồng nhau."""
    found = gazetteer_subspans(text)
    found += fuzzy_subspans(text, found)
    # Luật cú pháp giữ lại để bắt đơn vị KHÔNG có trong danh mục (status
    # not_found), thứ mà cách tra danh mục ở trên theo định nghĩa không thấy.
    for kind, pat in SPAN_PATTERNS:
        for m in pat.finditer(text):
            found.append(SubSpan(m.start(), m.end(), kind, m.group(0)))

    # tên tỉnh trần, kể cả không dấu: "Hanoi", "Nghệ An", "Da Nang".
    # CHỈ nhận cấp tỉnh — tên quận trần ("Ba Đình Square", "hồ Hoàn Kiếm")
    # gần như luôn là địa danh chứ không phải địa chỉ.
    for m in _NAME_RE.finditer(text):
        if norm_key(m.group(0)) not in PROVINCE_KEYS:
            continue
        # "số 5 đường Hà Nội" -> Hà Nội là TÊN ĐƯỜNG, không phải tỉnh
        if _STREET_BEFORE.search(text[:m.start()]):
            continue
        found.append(SubSpan(m.start(), m.end(), "province", m.group(0)))

    found = [_extend_hyphen(s, text) for s in found]

    # bỏ span nằm gọn trong span khác ("Quảng Nam" ⊂ "tỉnh Quảng Nam")
    found.sort(key=lambda s: (s.start, -(s.end - s.start)))
    kept = []
    for s in found:
        if any(k.start <= s.start and s.end <= k.end and k is not s for k in found
               if (k.end - k.start) > (s.end - s.start)):
            continue
        if kept and kept[-1].start == s.start and kept[-1].end == s.end:
            continue
        kept.append(s)
    return kept


def group_subspans(text: str, subs, max_gap: int = 30):
    """Gộp các cụm chỉ cách nhau dấu phẩy/space thành 1 địa chỉ."""
    groups = []
    for s in subs:
        if groups:
            prev = groups[-1]
            gap = text[prev[-1].end:s.start]
            if len(gap) <= max_gap and _GAP_RE.fullmatch(gap):
                prev.append(s)
                continue
        groups.append([s])
    return [resolve_cities(g) for g in groups]


# ------------------------------------------------------------ chuẩn hoá


_EN_SUFFIX = re.compile(r"\b([^,\n]+?)\s+(Ward|District|Province|City)\b",
                        re.IGNORECASE)
_EN_PREFIX = {"ward": "Phường", "district": "Quận", "province": "Tỉnh",
              "city": ""}


def _en_to_vi(m) -> str:
    """'Dien Bien Ward' -> 'Phường Dien Bien' để thư viện tra được."""
    return f"{_EN_PREFIX[m.group(2).lower()]} {m.group(1).strip()}".strip()


def _named_above_ward(flat: str, ward_key: str) -> bool:
    """Tên này CHỈ được văn bản ghi ở cấp huyện/thành phố, không ở cấp xã.

    "TT. Cang Long, H. Cang Long": tên đứng ở cả hai cấp, nên vẫn là cấp xã.
    """
    above = False
    for part in re.split(r"[,\n]", flat):
        part = part.strip()
        m = GZ.PREFIX_RE.match(part)
        if GZ.key(part[m.end():] if m else part) != ward_key:
            continue
        if m is None or m.lastgroup == "ward":
            return False
        above = True
    return above


def parse_admin(text: str):
    """AdminUnit + mode, hoặc (None, None).

    Việt Nam bỏ cấp quận/huyện từ 1/7/2025, và một tài liệu có thể chứa cả địa
    chỉ cũ lẫn mới. KHÔNG được lấy kết quả LEGACY chỉ vì nó ra được tên tỉnh:
    với "phường Ba Đình, thành phố Hà Nội" (phường mới), danh mục cũ trả về
    `district=Quận Ba Đình, ward=None` — tức biến một PHƯỜNG thành QUẬN và
    đánh mất cấp xã. Vì vậy phải chạy cả hai danh mục rồi chấm điểm.
    """
    # Thư viện chỉ hiểu tiền tố tiếng Việt. "4 Ward, Cai Lay District" nó không
    # tra ra được cấp xã, nên thử thêm bản đã viết lại sang dạng tiền tố.
    variants = [text]
    rewritten = _EN_SUFFIX.sub(_en_to_vi, text)
    if rewritten != text:
        variants.append(rewritten)

    flat_text = GZ.fold(text)
    results = []
    for src in variants:
        for mode in (ParseMode.LEGACY, ParseMode.FROM_2025):
            try:
                unit = parse_address(src, mode=mode)
            except Exception:
                continue
            if unit and unit.province:
                results.append((mode, unit))
    if not results:
        return None, None

    # Tên cấp xã ghi trong văn bản, để đối chiếu với tên danh mục trả về.
    surface_ward = None
    m_w = re.search(rf"\b{_P_WARD}\s+([^,\n]+)", text)
    if m_w:
        surface_ward = GZ.key(m_w.group(1))
    else:
        # dạng hậu tố tiếng Anh: "4 Ward", "Dien Bien Ward"
        m_en = re.search(r"([^,\n]+?)\s+ward\b", GZ.fold(text))
        if m_en:
            surface_ward = GZ.key(m_en.group(1).split()[-1]
                                  if m_en.group(1).strip().isdigit()
                                  else m_en.group(1))

    def ward_trustworthy(u) -> bool:
        """Tên cấp xã danh mục trả về có đúng là tên ghi trong văn bản không.

        Thư viện khớp khá lỏng: 'phường Long Hòag, quận Phú Tân, An Giang' làm
        danh mục 2025 trả về 'Xã An Phú' — một xã CÓ THẬT nhưng không liên quan.
        Không kiểm ở đây thì ta sẽ ưu tiên đúng cái kết quả sai đó chỉ vì nó có
        cấp xã.
        """
        if u.ward is None:
            return False
        k = GZ.key(GZ._TYPE_WORD.sub("", GZ.fold(u.ward)))
        if surface_ward is None:
            # "thành phố Thủ Đức" ghi rõ cấp huyện: không được đọc thành
            # "Phường Thủ Đức" chỉ vì danh mục 2025 có phường trùng tên.
            return not _named_above_ward(flat_text, k)
        return (k == surface_ward or k in surface_ward
                or surface_ward in k
                or GZ._edit_within(k, surface_ward, 2))

    def score(item):
        _, u = item
        # ưu tiên danh mục tra được tới cấp xã ĐÚNG TÊN, rồi tới cấp huyện.
        # Trùng khít hơn chứa nhau: "Phường 1 Bảo Lộc" là phường mới, đừng
        # để "Phường 1" của danh mục cũ thắng.
        exact = (u.ward is not None and surface_ward is not None
                 and GZ.key(GZ._TYPE_WORD.sub("", GZ.fold(u.ward)))
                 == surface_ward)
        return (ward_trustworthy(u), exact, u.district is not None)

    best = max(score(r) for r in results)
    # hoà điểm thì giữ LEGACY, vì phần lớn văn bản lưu trữ vẫn là địa chỉ cũ
    for r in results:
        if score(r) == best:
            return r[1], r[0]
    return None, None


def surface_of(subs, kind):
    for s in subs:
        if s.kind == kind:
            return s.text
    return None


def _same_unit(official: str | None, surface: str | None) -> bool:
    """Tên danh mục trả về có đúng là đơn vị ghi trong văn bản không."""
    if not official or not surface:
        return official is not None
    a = GZ.key(GZ._TYPE_WORD.sub("", GZ.fold(official)))
    b = GZ.key(GZ._TYPE_WORD.sub("", GZ.fold(surface)))
    if not a or not b:
        return False
    return a == b or a in b or b in a or GZ._edit_within(a, b, 2)


def make_record(chunk_index: int, chunk: str, subs):
    start, end = subs[0].start, subs[-1].end
    value = chunk[start:end]
    ward = surface_of(subs, "ward")
    district = surface_of(subs, "district")
    province = surface_of(subs, "province")

    unit, mode = parse_admin(value)
    resolved = unit is not None

    # Danh mục có thể trả về tên KHÁC hẳn tên ghi trong văn bản (thư viện khớp
    # lỏng): 'quận Phú Tân' -> 'Huyện An Phú'. Bỏ đi thay vì để lọt ra ngoài,
    # vì chuẩn hoá sai âm thầm là kiểu hỏng tệ nhất cho hệ thống tiêu thụ.
    ward_norm = unit.ward if resolved else None
    district_norm = (unit.district if resolved and unit.show_district else None)
    if ward_norm and not (ward and _same_unit(ward_norm, ward)):
        ward_norm = None
    if district_norm and not _same_unit(district_norm, district):
        district_norm = None

    # Mã và toạ độ phải đi theo tên: tên đã bị bác thì mã cũng bị bác, nếu
    # không bên dùng sẽ ghép theo mã của một đơn vị không liên quan. Đơn vị bị
    # bác ở cấp nào thì toạ độ (của cấp sâu nhất) cũng không còn nghĩa.
    rejected = resolved and (
        (unit.ward is not None and ward_norm is None)
        or (unit.district is not None and unit.show_district
            and district_norm is None))
    district_rejected = (resolved and unit.show_district
                         and unit.district is not None
                         and district_norm is None)

    if ward:
        if ward_norm:
            status = "ok"
        elif district or province:
            # ghi đủ cấp nhưng danh mục không có / không khớp đơn vị cấp xã này
            status = "not_found"
        else:
            status = "ambiguous"   # "phường 1" -> trùng ở rất nhiều tỉnh
    else:
        status = "partial" if (district or province) else "ambiguous"

    return {
        "ward": ward,
        "value": value,
        "status": status,
        "district": district,
        "province": province,
        "chunk_index": chunk_index,
        "start_position": start,
        "end_position": end,
        # --- chuẩn hoá (không nằm trong span)
        # Việt Nam bỏ cấp quận/huyện từ 1/7/2025. Một tài liệu có thể chứa cả
        # địa chỉ cũ lẫn mới, nên ghi rõ địa chỉ này khớp danh mục nào.
        "admin_era": ("legacy" if mode == ParseMode.LEGACY else "from_2025")
                     if resolved else None,
        "ward_norm": ward_norm,
        "district_norm": district_norm,
        "province_norm": unit.short_province if resolved else None,
        "province_code": unit.province_code if resolved else None,
        "district_code": (unit.district_code
                          if resolved and not district_rejected else None),
        "ward_code": unit.ward_code if ward_norm else None,
        "latitude": unit.latitude if resolved and not rejected else None,
        "longitude": unit.longitude if resolved and not rejected else None,
        "inferred_admin": False,
        "street": None,
    }


# --------------------------------------------------------------- lọc/dedup


def filter_records(records):
    """Bỏ nhiễu cấp tài liệu.

    1. Nếu tài liệu có ít nhất một địa chỉ tới cấp phường/xã thì mọi record
       không có phường đều là nhiễu — "Hanoi" trong câu tiếng Anh, "TP.HCM"
       trong mệnh đề "cách TP.HCM 100km", "Quận 1" trong "cách trung tâm Quận 1".
    2. Ngược lại (tài liệu chỉ nói tới tỉnh) thì gộp các record cùng một tỉnh,
       ưu tiên biến thể có dấu: "Nghệ An" thắng "Nghe An".
    """
    if any(r["ward"] for r in records):
        return [r for r in records if r["ward"]]

    best = {}
    for r in records:
        key = r["province_code"] or norm_key(r["province"] or r["value"])
        cur = best.get(key)
        if cur is None or _prov_rank(r) > _prov_rank(cur):
            best[key] = r
    return list(best.values())


def _prov_rank(r):
    return (has_accents(r["value"]), len(r["value"]), -r["chunk_index"])


# ----------------------------------------------- suy luận ngữ cảnh (opt-in)


def find_streets(text: str):
    spans = []
    for pat in STREET_PATTERNS:
        for m in pat.finditer(text):
            spans.append((m.start(), m.end(), m.group(0)))
    spans.sort()
    out = []
    for s, e, t in spans:
        if out and s < out[-1][1]:
            continue
        out.append((s, e, t))
    return out


def street_key(text: str):
    """'1 Doc Lap Street' và 'số 1 đường Độc Lập' -> ('1', 'doclap')."""
    t = re.sub(r"\b(Street|Road|Avenue|Boulevard|Lane)\b", "", text).strip()
    m = re.match(r"^(?:[Ss]ố\s*)?(\d+[A-Za-z]?)\b", t)
    num = m.group(1).lower() if m else ""
    name = re.sub(r"^(?:[Ss]ố\s*)?(?:\d+[A-Za-z]?)?\s*(?:[Đđ]ường|[Pp]hố|[Nn]gõ|[Hh]ẻm)?\s*",
                  "", t, count=1)
    return num, norm_key(name)


def add_context_records(chunks, records):
    """Gán tên đường vào ngữ cảnh hành chính của tài liệu (suy luận)."""
    ctx = next((r for r in records if r["ward"]), None)
    if ctx is None:
        return records

    taken = {street_key(r["value"]) for r in records}
    extra = {}
    for ci, chunk in enumerate(chunks):
        for s, e, text in find_streets(chunk):
            if any(r["chunk_index"] == ci and r["start_position"] <= s < r["end_position"]
                   for r in records):
                continue
            key = street_key(text)
            if key in taken or key in extra:
                continue
            rec = dict(ctx)
            rec.update(
                value=text,
                street=text,
                chunk_index=ci,
                start_position=s,
                end_position=e,
                status="inferred",
                inferred_admin=True,
            )
            extra[key] = rec
    return records + list(extra.values())


# --------------------------------------------------- GLiNER (chẩn đoán)
#
# GLiNER KHÔNG tham gia quyết định output. Với format span-faithful này, ranh
# giới ward/district/province phải khớp chính xác tới từng ký tự, mà NER
# zero-shot không cho được điều đó — regex tiền tố + gazetteer thì cho.
# Giữ lại để đối chiếu recall: xem SLM bắt được gì mà rule bỏ sót.

DEFAULT_LABELS = ["address", "street", "ward", "district", "province", "city"]


def resolve_device(device="auto", verbose=True):
    """'auto' -> 'cuda' nếu có GPU dùng được, ngược lại 'cpu'.

    Thử cấp phát thật, vì torch bản +cpu hoặc driver lệch phiên bản vẫn có thể
    qua được torch.cuda.is_available() rồi mới lỗi lúc .to('cuda').
    """
    import torch

    if device == "cpu":
        return "cpu"
    forced = device == "cuda"
    if not torch.cuda.is_available():
        if forced:
            raise RuntimeError(
                f"--device cuda nhưng torch không thấy GPU (torch "
                f"{torch.__version__}). Cài bản CUDA hoặc dùng --device cpu."
            )
        if verbose:
            print(f"[device] cpu (torch {torch.__version__}, không có CUDA)")
        return "cpu"
    try:
        torch.zeros(1, device="cuda")
    except Exception as e:
        if forced:
            raise
        if verbose:
            print(f"[device] cpu (CUDA có nhưng không dùng được: {e})")
        return "cpu"
    if verbose:
        print(f"[device] cuda -> {torch.cuda.get_device_name(0)}")
    return "cuda"


class GlinerTagger:
    def __init__(self, model_name="urchade/gliner_multi-v2.1", device="auto",
                 labels=None, threshold=0.35, verbose=True):
        from gliner import GLiNER
        from pathlib import Path

        self.labels = labels or DEFAULT_LABELS
        self.threshold = threshold
        self.device = resolve_device(device, verbose=verbose)
        self.model_name = model_name
        # Path local (WEIGHT_DIR/…) → chỉ đọc đĩa, không gọi mạng.
        local_only = Path(model_name).is_dir()
        if verbose:
            where = "local" if local_only else "hub"
            print(f"[ner] nạp model ({where}): {model_name}")
        model = GLiNER.from_pretrained(
            model_name, local_files_only=local_only)
        try:
            model = model.to(self.device)
        except Exception as e:
            if self.device == "cpu":
                raise
            print(f"[device] chuyển model sang GPU thất bại ({e}) -> dùng cpu")
            self.device = "cpu"
            model = model.to("cpu")
        self.model = model.eval()

    def spans(self, texts, batch_size=8):
        """list[str] -> list[list[dict]]; OOM thì tự tụt về CPU."""
        out = []
        for i in range(0, len(texts), batch_size):
            chunk = texts[i:i + batch_size]
            try:
                preds = self.model.batch_predict_entities(
                    chunk, self.labels, threshold=self.threshold
                )
            except (RuntimeError, MemoryError) as e:
                if self.device != "cuda" or "out of memory" not in str(e).lower():
                    raise
                import torch

                print("[device] CUDA hết VRAM -> chuyển sang cpu")
                torch.cuda.empty_cache()
                self.model = self.model.to("cpu")
                self.device = "cpu"
                preds = self.model.batch_predict_entities(
                    chunk, self.labels, threshold=self.threshold
                )
            out.extend(preds)
        return out


# ------------------------------------------------------------------ main


def nfc_with_offsets(text: str):
    """(bản NFC, bảng vị trí NFC -> vị trí trong bản gốc).

    Văn bản từ macOS và nhiều PDF lưu dấu thành ký tự riêng (NFD), làm mọi phép
    so khớp hỏng. Bản NFC chỉ để tra cứu; kết quả trả về vẫn tính theo bản gốc.
    Bảng là None khi văn bản vốn đã NFC (trường hợp phổ biến).
    """
    if unicodedata.is_normalized("NFC", text):
        return text, None
    out, offsets, i = [], [], 0
    while i < len(text):
        j = i + 1
        while j < len(text) and (unicodedata.combining(text[j])
                                 or not unicodedata.is_normalized(
                                     "NFC", text[j - 1:j + 1])):
            j += 1
        piece = unicodedata.normalize("NFC", text[i:j])
        out.append(piece)
        offsets.extend([i] * len(piece))
        i = j
    offsets.append(len(text))
    return "".join(out), offsets


def extract_with_trace(chunks, infer_context=False, tagger=None, sw=None,
                       finder=None):
    """Trả về locations + kết quả trung gian từng bước (cho web demo).

    `finder` thay cho `find_subspans` (nhánh hybrid dùng). Truyền qua tham số,
    KHÔNG gán đè hàm của module: API phục vụ nhiều request cùng lúc.
    """
    sw = sw or Stopwatch()
    finder = finder or find_subspans
    all_subs, raw = [], []
    originals = list(chunks)
    folded = [nfc_with_offsets(c) for c in originals]
    chunks = [c for c, _ in folded]

    with sw.stage("1. quét span"):
        per_chunk = [finder(c) for c in chunks]
    for ci, subs in enumerate(per_chunk):
        for s in subs:
            all_subs.append({"chunk_index": ci, "start": s.start, "end": s.end,
                             "kind": s.kind, "text": s.text})

    with sw.stage("2. gộp cụm"):
        groups = [(ci, group_subspans(chunks[ci], subs))
                  for ci, subs in enumerate(per_chunk)]

    with sw.stage("3. chuẩn hoá (parse_address)"):
        for ci, gs in groups:
            for g in gs:
                raw.append(make_record(ci, chunks[ci], g))

    ner = None
    if tagger:
        with sw.stage("NER (chẩn đoán)"):
            ner = [
                {"chunk_index": ci, "text": e["text"], "label": e["label"],
                 "score": round(e["score"], 3), "start": e["start"], "end": e["end"]}
                for ci, ents in enumerate(tagger.spans(list(chunks)))
                for e in ents
            ]

    with sw.stage("4. lọc & dedup"):
        locations = filter_records(raw)
    if infer_context:
        with sw.stage("5. suy luận ngữ cảnh"):
            locations = add_context_records(chunks, locations)
    locations.sort(key=lambda r: (r["chunk_index"], r["start_position"]))

    # trả mọi vị trí về toạ độ của văn bản gốc
    if any(table for _, table in folded):
        for r in {id(r): r for r in [*raw, *locations]}.values():
            ci = r["chunk_index"]
            table = folded[ci][1]
            if table is None:
                continue
            for pos in ("start_position", "end_position"):
                r[pos] = table[r[pos]]
            r["value"] = originals[ci][r["start_position"]:r["end_position"]]
        for s in [*all_subs, *(ner or [])]:
            table = folded[s["chunk_index"]][1]
            if table is not None:
                s["start"], s["end"] = table[s["start"]], table[s["end"]]

    return {
        "subspans": all_subs,
        "raw_records": raw,
        "locations": locations,
        "ner": ner,
        "timing": sw.report(len(chunks), sum(len(c) for c in chunks)),
    }


def extract(chunks, infer_context=False, tagger=None, finder=None):
    return {"locations": extract_with_trace(
        chunks, infer_context, tagger, finder=finder)["locations"]}


def benchmark(chunks, infer_context=False, repeat=5, warmup=1):
    """Chạy nhiều lần lấy trung bình. Lần đầu luôn chậm hơn (import lười, cache
    regex, gazetteer chưa nóng) nên mặc định bỏ 1 vòng warmup."""
    for _ in range(max(0, warmup)):
        extract_with_trace(chunks, infer_context)

    runs, totals = [], []
    for _ in range(max(1, repeat)):
        sw = Stopwatch()
        trace = extract_with_trace(chunks, infer_context, sw=sw)
        runs.append(trace["timing"])
        totals.append(trace["timing"]["total_ms"])

    names = list(runs[0]["stages_ms"])
    mean = {n: sum(r["stages_ms"][n] for r in runs) / len(runs) for n in names}
    total = sum(mean.values())
    totals.sort()
    return {
        "repeat": len(runs),
        "stages_ms": {n: round(v, 3) for n, v in mean.items()},
        "stages_pct": {n: round(100 * v / total, 1) if total else 0.0
                       for n, v in mean.items()},
        "total_ms": round(total, 3),
        "min_ms": round(totals[0], 3),
        "max_ms": round(totals[-1], 3),
        "median_ms": round(totals[len(totals) // 2], 3),
        "n_chunks": runs[0]["n_chunks"],
        "n_chars": runs[0]["n_chars"],
        "ms_per_chunk": round(total / runs[0]["n_chunks"], 3) if runs[0]["n_chunks"] else 0,
        "chars_per_sec": round(runs[0]["n_chars"] / (total / 1000)) if total else 0,
    }


SLIM_FIELDS = ["ward", "value", "status", "district", "province",
               "chunk_index", "start_position", "end_position"]


def slim(locations):
    return [{k: r[k] for k in SLIM_FIELDS} for r in locations]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", help="file JSON: {\"chunks_original\": [...]} "
                                  "hoặc một mảng chuỗi")
    ap.add_argument("-o", "--output")
    ap.add_argument("--infer-context", action="store_true",
                    help="gán tên đường vào ngữ cảnh hành chính của tài liệu")
    ap.add_argument("--slim", action="store_true",
                    help="chỉ xuất 8 trường như expected_output")
    ap.add_argument("--echo-chunks", action="store_true",
                    help="kèm chunks_original trong output")
    ap.add_argument("--time", action="store_true", help="in thời gian từng bước")
    ap.add_argument("--repeat", type=int, default=5,
                    help="số vòng lặp khi đo (--time), mặc định 5")
    args = ap.parse_args()

    with open(args.input, encoding="utf-8") as f:
        data = json.load(f)
    chunks = data["chunks_original"] if isinstance(data, dict) else data

    locs = extract(chunks, args.infer_context)["locations"]

    if args.time:
        b = benchmark(chunks, args.infer_context, repeat=args.repeat)
        width = max(len(n) for n in b["stages_ms"])
        print(f"\n{b['n_chunks']} chunk / {b['n_chars']} ký tự, "
              f"trung bình {b['repeat']} vòng (bỏ 1 warmup)")
        for name, ms in b["stages_ms"].items():
            pct = b["stages_pct"][name]
            print(f"  {name:<{width}}  {ms:8.3f} ms  {pct:5.1f}%  "
                  f"{'█' * round(pct / 2)}")
        print(f"  {'TỔNG':<{width}}  {b['total_ms']:8.3f} ms         "
              f"(min {b['min_ms']:.3f} / median {b['median_ms']:.3f} "
              f"/ max {b['max_ms']:.3f})")
        print(f"  -> {b['ms_per_chunk']:.3f} ms/chunk, "
              f"{b['chars_per_sec']:,} ký tự/giây\n")

    result = {"locations": slim(locs) if args.slim else locs}
    if args.echo_chunks:
        result["chunks_original"] = chunks

    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"-> {args.output}")
    print(text)


if __name__ == "__main__":
    main()

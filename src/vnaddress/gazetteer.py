"""Tra cứu đơn vị hành chính, chịu được sai lệch dấu / hoa thường / viết tắt.

Ý tưởng: dùng danh mục hành chính làm BỘ LỌC thay cho luật viết hoa.

Bản trước bắt buộc tên riêng viết hoa chữ đầu để "quan trọng nhất" không bị
đọc thành "quận Trọng". Cái giá phải trả là mất sạch địa chỉ không dấu và địa
chỉ viết thường — hai dạng rất phổ biến trong dữ liệu logistics.

Ở đây thay bằng: khớp lỏng (bỏ dấu, bỏ phân biệt hoa thường, chấp nhận viết
tắt P./Q./TX.), rồi **tra danh mục để xác nhận**. "quan trọng" -> "trong"
không phải tên quận nào nên bị loại; "quan Ba Dinh" -> "badinh" có trong danh
mục nên được nhận. Bộ lọc này chặt hơn luật viết hoa mà lại không kén cách viết.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# --------------------------------------------------- bỏ dấu GIỮ NGUYÊN ĐỘ DÀI


def _build_fold_table():
    """Bảng ánh xạ 1 ký tự -> 1 ký tự, để offset trong văn bản không đổi.

    unicodedata.normalize('NFD') tách dấu thành ký tự riêng nên làm lệch độ
    dài; ở đây mỗi ký tự có dấu được thay bằng đúng một ký tự không dấu.
    """
    table = {}
    for cp in range(0xC0, 0x1F00):
        ch = chr(cp)
        base = "".join(c for c in unicodedata.normalize("NFD", ch)
                       if unicodedata.category(c) != "Mn")
        if len(base) == 1 and base.isascii() and base.isalpha():
            table[cp] = base.lower()
    for cp in (ord("đ"), ord("Đ")):
        table[cp] = "d"
    for cp in range(ord("A"), ord("Z") + 1):
        table[cp] = chr(cp).lower()
    return table


FOLD = _build_fold_table()


def fold(text: str) -> str:
    """'Phường Điện Biên' -> 'phuong dien bien', độ dài giữ nguyên."""
    return text.translate(FOLD)


def key(text: str) -> str:
    """Khoá tra cứu: bỏ dấu, bỏ mọi ký tự không phải chữ/số."""
    return re.sub(r"[^a-z0-9]", "", fold(text))


# ------------------------------------------------------------ chỉ mục danh mục

WARD_IDX: dict[str, list[dict]] = {}
DIST_IDX: dict[str, list[dict]] = {}
PROV_IDX: dict[str, list[dict]] = {}


_PAREN = re.compile(r"\s*\([^)]*\)\s*$")
_TYPE_WORD = re.compile(
    r"^(?:thanh\s+pho|thi\s+tran|thi\s+xa|dac\s+khu|phuong|xa|quan|huyen|tinh)\s+"
)


def _aliases(short: str):
    """Các cách gọi của một đơn vị, để tra được dù nguồn viết kiểu nào.

    Danh mục nhà nước có hai chỗ bất tiện:
      - tên trùng thì thêm hậu tố phân biệt: 'Cai Lậy (Thị xã)'
      - đơn vị đánh số thì giữ luôn cấp: wardShort của 'Phường 3' là 'Phường 3'
    Nên phải index thêm bản đã bóc ngoặc và bóc tiền tố cấp.
    """
    if not short:
        return []
    out = {short}
    bare = _PAREN.sub("", short)
    out.add(bare)
    out.add(_TYPE_WORD.sub("", fold(bare)))
    return [a for a in out if a]


def _add(idx, entry, short):
    for alias in _aliases(short):
        k = key(alias)
        if k:
            idx.setdefault(k, []).append(entry)


@lru_cache(maxsize=1)
def build_indices():
    """Nạp một lần từ SQLite của vietnamadminunits (~30 ms, ~13.400 bản ghi)."""
    from vietnamadminunits.database import query

    for r in query("SELECT provinceShort, districtShort, wardShort, "
                   "province, district, ward FROM admin_units_legacy"):
        e = {"era": "legacy", "province": r["province"],
             "district": r["district"], "ward": r["ward"],
             "province_key": key(r["provinceShort"]),
             "district_key": key(r["districtShort"] or ""),
             "ward_key": key(r["wardShort"] or "")}
        _add(WARD_IDX, e, r["wardShort"])
        _add(DIST_IDX, e, r["districtShort"])
        _add(PROV_IDX, e, r["provinceShort"])

    for r in query("SELECT provinceShort, wardShort, province, ward "
                   "FROM admin_units"):
        e = {"era": "from_2025", "province": r["province"], "district": None,
             "ward": r["ward"], "province_key": key(r["provinceShort"]),
             "district_key": "", "ward_key": key(r["wardShort"] or "")}
        _add(WARD_IDX, e, r["wardShort"])
        _add(PROV_IDX, e, r["provinceShort"])

    # "TP HCM" / "TPHCM": viết tắt phổ biến nhất, danh mục không có
    PROV_IDX.setdefault("hcm", []).extend(PROV_IDX.get("hochiminh", []))

    return WARD_IDX, DIST_IDX, PROV_IDX


INDEX_OF = {"ward": WARD_IDX, "district": DIST_IDX, "province": PROV_IDX}


def lookup(level: str, name: str):
    """Danh sách bản ghi danh mục khớp tên này ở cấp đã cho."""
    build_indices()
    # 'city' / label NER lạ không có index riêng — trả [] thay vì KeyError
    idx = INDEX_OF.get(level)
    if idx is None:
        return []
    return idx.get(key(name), [])


def exists(level: str, name: str) -> bool:
    return bool(lookup(level, name))


# ------------------------------------------------------------- tiền tố cấp

# Khớp trên văn bản ĐÃ fold. Dạng viết tắt bắt buộc có dấu chấm để "p" trong
# "p hải" hay "q" đứng lẻ không bị nhận nhầm.
PREFIXES = [
    ("ward", r"phuong|xa|thi\s+tran|dac\s+khu|p\.|x\.|tt\."),
    ("district", r"quan|huyen|thi\s+xa|q\.|h\.|tx\."),
    ("city", r"thanh\s+pho|tp\.?"),          # tỉnh HOẶC huyện, quyết định sau
    ("province", r"tinh"),
]

PREFIX_RE = re.compile(
    "|".join(f"(?P<{lv}>\\b(?:{pat})\\s*)" for lv, pat in PREFIXES)
)

# Tên đơn vị: tối đa 5 từ, hoặc thuần số ("phường 12")
NAME_TOKEN = re.compile(r"[a-z0-9]+")
MAX_NAME_TOKENS = 5


# Hậu tố kiểu tiếng Anh, khớp trên văn bản đã fold nên không kén hoa thường:
# "Dien Bien Ward", "BACH DANG WARD", "phuoc the ward" đều nhận.
SUFFIX_RE = re.compile(r"\b(?P<ward>ward)\b|\b(?P<district>district)\b"
                       r"|\b(?P<province>province|city)\b")


def prev_tokens(flat: str, pos: int, limit: int = MAX_NAME_TOKENS):
    """Các từ đứng ngay TRƯỚC `pos`, trả về theo thứ tự gần -> xa."""
    out, p = [], pos
    for _ in range(limit):
        m = None
        for cand in NAME_TOKEN.finditer(flat, max(0, p - 40), p):
            m = cand
        if not m or m.end() < p - 1:
            break
        out.append((m.group(0), m.start()))
        p = m.start()
    return out


def match_before_suffix(flat: str, pos: int, level: str):
    """Tên đứng trước hậu tố tiếng Anh. Trả về (start, hits) hoặc (None, [])."""
    best_start, best_hits, parts = None, [], []
    for tok, start in prev_tokens(flat, pos):
        parts.insert(0, tok)
        hits = lookup(level, "".join(parts))
        if hits:
            best_start, best_hits = start, [(level, h) for h in hits]
    return best_start, best_hits


# ------------------------------------------------------------- khớp mờ

_PREFIX_BUCKET: dict[tuple[str, str], list[str]] = {}


def _bucket_key(level: str, k: str):
    return (level, k[:3])


@lru_cache(maxsize=1)
def _build_buckets():
    """Nhóm khoá theo 3 ký tự đầu để khớp mờ không phải quét cả 13.000 khoá."""
    build_indices()
    for level, idx in INDEX_OF.items():
        for k in idx:
            if len(k) >= 3:
                _PREFIX_BUCKET.setdefault(_bucket_key(level, k), []).append(k)
    return _PREFIX_BUCKET


def _edit_within(a: str, b: str, limit: int) -> bool:
    """Khoảng cách sửa đổi giữa a và b có <= limit không (dừng sớm)."""
    if abs(len(a) - len(b)) > limit:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return False
        prev = cur
    return prev[-1] <= limit


def fuzzy_lookup(level: str, name: str, max_edits: int = 1):
    """Tra gần đúng, cho tên gõ sai chính tả ('Long Hòag' -> 'Long Hòa').

    Chỉ dùng làm phương án dự phòng khi tra chính xác không ra, và bên gọi
    PHẢI kiểm tra tiếp bằng ràng buộc phả hệ — một mình khoảng cách sửa đổi
    không đủ chặt, rất nhiều tên xã chỉ khác nhau đúng một ký tự.
    """
    k = key(name)
    if len(k) < 5:                       # tên ngắn thì 1 ký tự sai là tên khác
        return []
    _build_buckets()
    out = []
    # sai chính tả thường ở giữa/cuối, nên vẫn dò cả bucket lân cận theo 2 ký tự
    for bk, keys in _PREFIX_BUCKET.items():
        if bk[0] != level or bk[1][:2] != k[:2]:
            continue
        for cand in keys:
            if cand != k and _edit_within(k, cand, max_edits):
                out.extend(INDEX_OF[level][cand])
    return out


def links(entries, level: str, anchors) -> list:
    """Lọc entries còn lại những bản ghi ghép được với đơn vị đã biết.

    anchors: list (level, entries). Quan hệ kiểm tra là quan hệ THẬT trong danh
    mục — phường phải thuộc quận đó, quận phải thuộc tỉnh đó.
    """
    ok = []
    for e in entries:
        for a_level, a_entries in anchors:
            if a_level == level:
                continue
            for a in a_entries:
                same_prov = e["province_key"] == a["province_key"]
                # phải cùng tỉnh: "Châu Thành" là tên huyện ở nhiều tỉnh
                same_dist = (same_prov and e["district_key"] and
                             e["district_key"] == a["district_key"])
                if (level, a_level) in (("ward", "district"),
                                        ("district", "ward")):
                    if same_dist:
                        ok.append(e)
                        break
                elif same_prov:
                    ok.append(e)
                    break
            else:
                continue
            break
    return ok


def next_tokens(flat: str, pos: int, limit: int = MAX_NAME_TOKENS):
    """Các từ liền sau `pos`, tối đa `limit` từ, cách nhau nhiều nhất 1 dấu."""
    out, p = [], pos
    for _ in range(limit):
        m = NAME_TOKEN.search(flat, p)
        if not m:
            break
        gap = flat[p:m.start()]
        # Bình thường chỉ cho phép 1 ký tự ngăn cách. Nới lên 3 KHI VÀ CHỈ KHI
        # gap có gạch nối, để nuốt tên ghép ('Bà Rịa - Vũng Tàu') mà không
        # nuốt qua dấu phẩy ('phường X, quận Y' phải là hai cấp riêng).
        if len(gap) > (3 if "-" in gap else 1):
            break
        out.append((m.group(0), m.end()))
        p = m.end()
    return out


def match_after_prefix(flat: str, pos: int, level: str):
    """Từ vị trí `pos`, lấy cụm từ DÀI NHẤT tra được trong danh mục.

    Ưu tiên dài nhất để 'huyện Châu Thành' không bị cắt còn 'huyện Châu'.
    Trả về (end, [(cấp, bản_ghi), ...]) hoặc (None, []).
    """
    levels = ("province", "district") if level == "city" else (level,)
    best_end, best_hits, name = None, [], ""
    for tok, end in next_tokens(flat, pos):
        name += tok
        for lv in levels:
            hits = lookup(lv, name)
            if hits:
                best_end, best_hits = end, [(lv, h) for h in hits]
    return best_end, best_hits

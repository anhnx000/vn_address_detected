"""Chuyển địa chỉ theo đơn vị hành chính CŨ sang đơn vị SAU sáp nhập 1/7/2025.

Việt Nam bỏ cấp quận/huyện từ 1/7/2025: 63 tỉnh -> 34 tỉnh, ba cấp
(tỉnh > huyện > xã) rút còn hai cấp (tỉnh > xã). Bảng ánh xạ nằm trong
`vietnamadminunits` (`data/converter_2025.json`), dùng qua `convert_address()`.

Tham khảo: https://github.com/tranngocminhhieu/vietnamadminunits

Hàm `convert_address()` của thư viện KHÔNG báo lỗi khi không tra được — nó trả
về AdminUnit có `ward = None`. Nên ở đây phải tự phân loại kết quả để bên gọi
biết dòng nào dùng được, dòng nào cần người xem lại.
"""

from __future__ import annotations

import json
import pathlib
import unicodedata
from functools import lru_cache

import vietnamadminunits
from vietnamadminunits import (ConvertMode, ParseMode, convert_address,
                               parse_address)

from . import extractor as EA
from . import gazetteer as GZ


@lru_cache(maxsize=1)
def _divided_old_keys() -> frozenset[str]:
    """Đơn vị hành chính CŨ đã bị TÁCH ra thành nhiều phường/xã MỚI.

    `converter_2025.json` (đi kèm gói `vietnamadminunits`) có bảng
    `DICT_PROVINCE_WARD_DIVIDED`: với các đơn vị này, việc gán về đúng phường
    mới phụ thuộc ranh giới đường/số nhà — dữ liệu mà API không nhận đủ.
    Ta LUÔN lấy phương án mặc định (`isDefaultNewWard`, xem `_convert_offline`),
    nên kết quả có thể sai với 471/10.040 đơn vị cũ (~4,7%) rơi vào trường hợp
    này. Khoá ở đây là `{provinceKey}_{districtKey}_{wardKey}` của đơn vị CŨ,
    khớp định dạng cột *Key trong bảng `admin_units_legacy`.
    """
    p = pathlib.Path(vietnamadminunits.__file__).parent / "data" / "converter_2025.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    dv = data["DICT_PROVINCE_WARD_DIVIDED"]
    return frozenset(old_key for by_new_prov in dv.values() for old_key in by_new_prov)


def _is_ward_ambiguous(u) -> bool:
    old = getattr(u, "OldAdminUnit", None)
    if old is None or not old.ward_key:
        return False
    key = f"{old.province_key}_{old.district_key}_{old.ward_key}"
    return key in _divided_old_keys()


@lru_cache(maxsize=1)
def _current_province_keys() -> frozenset[str]:
    GZ.build_indices()
    return frozenset(e["province_key"] for es in GZ.PROV_IDX.values()
                     for e in es if e["era"] == "from_2025")


def _legacy_unit(text: str):
    try:
        return parse_address(text, mode=ParseMode.LEGACY, keep_street=True,
                             level=3)
    except Exception:
        return None


def _convert_offline(text: str):
    """(đơn vị mới, tên đường). KHÔNG BAO GIỜ gọi mạng.

    `convert_address()` nhận được tên đường ở một xã bị tách thì gửi cả địa chỉ
    sang dịch vụ geocoding ArcGIS: vừa lộ địa chỉ của người dùng ra ngoài, vừa
    hỏng khi chạy offline. Nên bóc tên đường ra trước, chỉ đưa vào bảng ánh xạ
    phần đơn vị hành chính.
    """
    old = _legacy_unit(text)
    if old is None or not old.province:
        # không có tỉnh thì bảng ánh xạ cũng không tra được gì
        return None, None
    admin = ", ".join(p for p in (old.ward, old.district, old.province) if p)
    new = convert_address(admin, mode=ConvertMode.CONVERT_2025)
    return new, old.street


def _without_district(text: str):
    """Địa chỉ 'xã X, <tỉnh cũ>' thiếu cấp huyện.

    Trả về (đơn vị mới, True) nếu mọi xã X của tỉnh cũ đó đều về CÙNG một đơn
    vị mới; (None, True) nếu tỉnh đã bị bỏ nhưng không xác định được; và
    (None, False) nếu tỉnh ghi trong văn bản vẫn còn tồn tại.
    """
    old = _legacy_unit(text)
    if old is None or not old.province:
        return None, False
    pk = GZ.key(old.short_province or "")
    if pk in _current_province_keys():
        return None, False
    found = {}
    for part in text.split(",")[:-1]:
        flat = GZ.fold(part.strip())
        m = GZ.PREFIX_RE.match(flat)
        if not m or m.lastgroup != "ward":
            continue
        for e in GZ.lookup("ward", flat[m.end():]):
            if e["era"] != "legacy" or e["province_key"] != pk or not e["ward"]:
                continue
            u = convert_address(f"{e['ward']}, {e['district']}, "
                                f"{e['province']}",
                                mode=ConvertMode.CONVERT_2025)
            found[u.ward_code, u.province_code] = u
    if len(found) == 1:
        u = next(iter(found.values()))
        if u.ward:
            return u, True
    return None, True


def _full(unit, street: str | None) -> str | None:
    parts = []
    if street:
        parts.append(street)
    if unit.ward:
        parts.append(unit.ward)
    if unit.province:
        parts.append(unit.province)
    return ", ".join(parts) or None


def convert_one(address: str, keep_street: bool = True) -> dict:
    """Chuyển một địa chỉ. Luôn trả về dict, không ném lỗi ra ngoài."""
    text = unicodedata.normalize("NFC", address or "").strip()
    if not text:
        return {"status": "failed", "note": "Chuỗi rỗng.", "new": None}

    # địa chỉ đầu vào đang thuộc danh mục nào
    unit_old, mode_old = EA.parse_admin(text)
    era = None
    if unit_old is not None:
        era = "legacy" if mode_old.value == "LEGACY" else "from_2025"

    # Đầu vào vốn đã theo đơn vị sau sáp nhập thì KHÔNG đưa qua bảng ánh xạ:
    # bảng chỉ có chiều cũ -> mới, đưa địa chỉ mới vào nó trả ward = None và
    # trông như thất bại. Dùng thẳng kết quả tra danh mục mới.
    guessed, abolished = (_without_district(text)
                          if era == "from_2025" and unit_old.ward
                          else (None, False))
    if era == "from_2025" and unit_old.ward and not abolished:
        street = unit_old.street if keep_street else None
        new = {
            "ward": unit_old.ward, "province": unit_old.province,
            "short_ward": unit_old.short_ward,
            "short_province": unit_old.short_province,
            "ward_code": unit_old.ward_code,
            "province_code": unit_old.province_code,
            "latitude": unit_old.latitude, "longitude": unit_old.longitude,
            "street": street,
        }
        new["full_address"] = _full(unit_old, street)
        return {"status": "already_new", "old_admin_era": era, "new": new,
                "note": "Đầu vào đã theo đơn vị sau sáp nhập; kết quả là bản "
                        "chuẩn hoá, không phải chuyển đổi."}

    try:
        u, street = _convert_offline(text)
        if guessed is not None:
            u = guessed
        if abolished:
            era = "legacy"      # văn bản ghi tên tỉnh đã bị bỏ
    except Exception as e:
        return {"status": "failed", "old_admin_era": era, "new": None,
                "note": f"{type(e).__name__}: {e}"}

    if u is None:
        return {"status": "failed", "old_admin_era": era, "new": None,
                "note": "Không tra được trong bảng ánh xạ 2025."}
    street = street if keep_street else None

    ambiguous = _is_ward_ambiguous(u)
    new = {
        "ward": u.ward, "province": u.province,
        "short_ward": u.short_ward, "short_province": u.short_province,
        "ward_code": u.ward_code, "province_code": u.province_code,
        "latitude": u.latitude, "longitude": u.longitude,
        "street": street,
        "ward_ambiguous": ambiguous,
    }
    new["full_address"] = _full(u, street)

    if u.ward and u.province:
        status, note = "converted", None
        if ambiguous:
            note = ("Đơn vị cũ này đã bị TÁCH thành nhiều phường/xã mới theo "
                    "ranh giới đường/số nhà. Kết quả trên là phương án MẶC "
                    "ĐỊNH của thư viện chuyển đổi — cần đối chiếu thủ công "
                    "nếu địa chỉ nằm gần ranh giới.")
    elif u.province:
        status = "province_only"
        note = ("Chỉ xác định được cấp tỉnh. Đầu vào thiếu phường/xã, hoặc "
                "phường/xã không tra được trong bảng ánh xạ.")
    else:
        status = "failed"
        note = "Không tra được trong bảng ánh xạ 2025."
    return {"status": status, "old_admin_era": era, "new": new, "note": note}


def convert_extracted(locs: list[dict], keep_street: bool = True) -> list[dict]:
    """Chuyển các địa chỉ ĐÃ trích xuất, không trích lại từ văn bản.

    Dùng bởi `POST /v1/extract_and_convert`: `locs` là kết quả nguyên bản của
    `extractor.extract()` / `ner.extract_hybrid()` — mỗi phần tử trả về ở đây
    ứng với ĐÚNG một phần tử trong `locs` theo thứ tự (không lọc, không gộp),
    để bên gọi ghép lại `old`/`new` theo chỉ số.
    """
    return [convert_one(loc["value"], keep_street) for loc in locs]


def convert_batch(addresses, chunks, keep_street=True, extract_fn=None):
    """Chuyển cả danh sách địa chỉ rời lẫn địa chỉ trích từ văn bản thô.

    `extract_fn` cho phép đổi engine trích xuất (luật / lai có model) mà không
    kéo `ner` vào module này — bản slim không cài thư viện model.
    """
    items = []
    extract_fn = extract_fn or (lambda ch: EA.extract(ch)["locations"])

    for addr in addresses:
        items.append({**convert_one(addr, keep_street),
                      "input": addr, "source": "addresses"})

    if chunks:
        for loc in extract_fn(chunks):
            # dùng cả tên đường nếu có, bảng ánh xạ khớp tốt hơn khi đủ ngữ cảnh
            text = loc["value"]
            items.append({
                **convert_one(text, keep_street),
                "input": text, "source": "chunks_original",
                "chunk_index": loc["chunk_index"],
                "start_position": loc["start_position"],
                "end_position": loc["end_position"],
            })
    return items

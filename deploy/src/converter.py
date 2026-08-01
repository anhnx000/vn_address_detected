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
from functools import lru_cache

import vietnamadminunits
from vietnamadminunits import ConvertMode, convert_address

from . import extractor as EA


@lru_cache(maxsize=1)
def _divided_old_keys() -> frozenset[str]:
    """Đơn vị hành chính CŨ đã bị TÁCH ra thành nhiều phường/xã MỚI.

    `converter_2025.json` (đi kèm gói `vietnamadminunits`) có bảng
    `DICT_PROVINCE_WARD_DIVIDED`: với các đơn vị này, việc gán về đúng phường
    mới phụ thuộc ranh giới đường/số nhà — dữ liệu mà API không nhận đủ.
    `convert_address()` LUÔN trả về phương án mặc định (`isDefaultNewWard`),
    bất kể có truyền street hay không (đã kiểm chứng bằng thực nghiệm), nên
    kết quả có thể sai với 471/10.040 đơn vị cũ (~4,7%) rơi vào trường hợp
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


def _full(unit, keep_street: bool) -> str | None:
    parts = []
    if keep_street and getattr(unit, "street", None):
        parts.append(unit.street)
    if unit.ward:
        parts.append(unit.ward)
    if unit.province:
        parts.append(unit.province)
    return ", ".join(parts) or None


def convert_one(address: str, keep_street: bool = True) -> dict:
    """Chuyển một địa chỉ. Luôn trả về dict, không ném lỗi ra ngoài."""
    text = (address or "").strip()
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
    if era == "from_2025" and unit_old.ward:
        new = {
            "ward": unit_old.ward, "province": unit_old.province,
            "short_ward": unit_old.short_ward,
            "short_province": unit_old.short_province,
            "ward_code": unit_old.ward_code,
            "province_code": unit_old.province_code,
            "latitude": unit_old.latitude, "longitude": unit_old.longitude,
            "street": unit_old.street if keep_street else None,
        }
        new["full_address"] = _full(unit_old, keep_street)
        return {"status": "already_new", "old_admin_era": era, "new": new,
                "note": "Đầu vào đã theo đơn vị sau sáp nhập; kết quả là bản "
                        "chuẩn hoá, không phải chuyển đổi."}

    try:
        u = convert_address(text, mode=ConvertMode.CONVERT_2025)
    except Exception as e:
        return {"status": "failed", "old_admin_era": era, "new": None,
                "note": f"{type(e).__name__}: {e}"}

    ambiguous = _is_ward_ambiguous(u)
    new = {
        "ward": u.ward, "province": u.province,
        "short_ward": u.short_ward, "short_province": u.short_province,
        "ward_code": u.ward_code, "province_code": u.province_code,
        "latitude": u.latitude, "longitude": u.longitude,
        "street": u.street if keep_street else None,
        "ward_ambiguous": ambiguous,
    }
    new["full_address"] = _full(u, keep_street)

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

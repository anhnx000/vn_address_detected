"""Kiểm thử chuyển địa chỉ cũ -> sau sáp nhập 1/7/2025."""

import socket
import unicodedata

import pytest
from vietnamadminunits.database import query

from vnaddress.converter import convert_one


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Mọi chuyển đổi phải chạy hoàn toàn offline."""
    def blocked(*a, **k):
        raise AssertionError("converter đã cố gọi mạng")

    import vietnamadminunits.converter.converter_2025 as lib
    monkeypatch.setattr(lib, "get_geo_location", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.mark.parametrize("old, status, ward, province", [
    ("xã Quảng Hưng, huyện Quảng Trạch, tỉnh Quảng Bình",
     "converted", "Xã Quảng Trạch", "Tỉnh Quảng Trị"),
    ("phường Bến Nghé, Quận 1, TP.HCM",
     "converted", "Phường Sài Gòn", "Thành phố Hồ Chí Minh"),
    ("phường Ba Đình, thành phố Hà Nội",
     "already_new", "Phường Ba Đình", "Thành phố Hà Nội"),
    ("đặc khu Phú Quốc, tỉnh An Giang",
     "already_new", "Đặc khu Phú Quốc", "Tỉnh An Giang"),
    ("Hà Giang", "province_only", None, "Tỉnh Tuyên Quang"),
    ("tỉnh Quảng Nam", "province_only", None, "Thành phố Đà Nẵng"),
    # tên cấp huyện trùng tên phường mới: không được đoán thành phường
    ("thành phố Thủ Đức, TP.HCM", "province_only", None, "Thành phố Hồ Chí Minh"),
    # tỉnh đã bị bỏ, thiếu cấp huyện: chỉ nhận khi đáp án là duy nhất
    ("phường Dĩ An, Bình Dương", "converted", "Phường Dĩ An",
     "Thành phố Hồ Chí Minh"),
    ("xã Tân Lập, tỉnh Bình Phước", "province_only", None, "Tỉnh Đồng Nai"),
])
def test_convert(old, status, ward, province):
    res = convert_one(old)
    assert res["status"] == status
    assert (res["new"]["ward"], res["new"]["province"]) == (ward, province)


@pytest.mark.parametrize("text", ["", "   ", "xyz"])
def test_unusable_input_fails_cleanly(text):
    assert convert_one(text)["status"] == "failed"


def test_street_in_divided_ward_stays_offline():
    """Thư viện gửi địa chỉ kiểu này sang ArcGIS; ta thì không."""
    res = convert_one("số 1 Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội")
    assert res["status"] == "converted"
    assert res["new"]["ward_ambiguous"] is True
    assert res["new"]["street"] == "Số 1 Độc Lập"
    assert res["new"]["full_address"].startswith("Số 1 Độc Lập, Phường Ba Đình")


def test_keep_street_false():
    res = convert_one("số 1 Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội",
                      keep_street=False)
    assert res["new"]["street"] is None
    assert res["new"]["full_address"] == "Phường Ba Đình, Thành phố Hà Nội"


def test_decomposed_unicode():
    text = "phường Bến Nghé, Quận 1, TP.HCM"
    assert convert_one(unicodedata.normalize("NFD", text)) == convert_one(text)


def test_every_legacy_ward_converts():
    rows = [r for r in query("SELECT province, district, ward "
                             "FROM admin_units_legacy") if r["ward"]]
    assert len(rows) > 10_000
    bad = [a for r in rows
           if convert_one(a := f"{r['ward']}, {r['district']}, {r['province']}")
           ["status"] != "converted"]
    assert bad == []


def test_every_current_ward_is_recognised_as_new():
    rows = [r for r in query("SELECT province, ward FROM admin_units") if r["ward"]]
    assert len(rows) == 3321
    bad = []
    for r in rows:
        res = convert_one(f"{r['ward']}, {r['province']}")
        new = res["new"] or {}
        if (res["status"], new.get("ward"), new.get("province")) != (
                "already_new", r["ward"], r["province"]):
            bad.append((r["ward"], r["province"], res["status"]))
    assert bad == []

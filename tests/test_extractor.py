"""Kiểm thử engine trích xuất."""

import threading
import time
import unicodedata

import pytest

from vnaddress import extractor as EA
from vnaddress import gazetteer as GZ
from vnaddress import ner as NER

FULL = "phường Điện Biên, quận Ba Đình, Hà Nội"


def locate(text):
    locs = EA.extract([text])["locations"]
    for loc in locs:
        assert text[loc["start_position"]:loc["end_position"]] == loc["value"]
    return locs


@pytest.mark.parametrize("text", [
    FULL,
    "phuong dien bien, quan ba dinh, ha noi",
    "PHƯỜNG ĐIỆN BIÊN, QUẬN BA ĐÌNH, HÀ NỘI",
    "P. Điện Biên, Q. Ba Đình, Hà Nội",
    "Dien Bien Ward, Ba Dinh District, Hanoi",
])
def test_writing_styles(text):
    [loc] = locate(text)
    assert (loc["status"], loc["ward_norm"], loc["province_norm"]) == (
        "ok", "Phường Điện Biên", "Hà Nội")


@pytest.mark.parametrize("text", [
    "", "  \n", "hoa huệ nở đẹp", "Ba Đình Square",
    "số 5 đường Hà Nội", "vấn đề quan trọng nhất",
])
def test_not_an_address(text):
    assert locate(text) == []


@pytest.mark.parametrize("form", ["NFD", "NFKD"])
def test_decomposed_unicode_keeps_original_offsets(form):
    """Văn bản từ macOS / PDF lưu dấu tách rời."""
    text = unicodedata.normalize(form, f"Trụ sở: số 1, {FULL}. Hết.")
    [loc] = locate(text)
    assert loc["status"] == "ok"
    assert unicodedata.normalize("NFC", loc["value"]) == FULL


def test_mixed_normalization_across_chunks():
    chunks = [f"A: {FULL}.", unicodedata.normalize("NFD", f"B: {FULL}.")]
    locs = EA.extract(chunks)["locations"]
    assert [loc["chunk_index"] for loc in locs] == [0, 1]
    for loc in locs:
        assert (chunks[loc["chunk_index"]][loc["start_position"]:loc["end_position"]]
                == loc["value"])


@pytest.mark.parametrize("prov", ["TP HCM", "TPHCM", "TP.HCM", "TP. HCM"])
def test_hcm_abbreviations(prov):
    text = f"phường 1, quận 3, {prov}"
    [loc] = locate(text)
    assert loc["value"] == text
    assert loc["province"] == prov


def test_city_is_not_read_as_ward_of_same_name():
    [loc] = locate("thành phố Thủ Đức, TP.HCM")
    assert loc["status"] == "partial"
    assert loc["ward_norm"] is None and loc["ward_code"] is None


def test_same_name_at_both_levels_is_still_a_ward():
    [loc] = locate("TT. Cang Long, H. Cang Long, Tra Vinh")
    assert loc["status"] == "ok"
    assert loc["ward_norm"] == "Thị trấn Càng Long"


def test_rejected_name_also_drops_its_codes():
    """Không trả mã của một đơn vị mà ta vừa bác tên."""
    for text in ["phường Long Hòag, quận Phú Tân, An Giang",
                 "xã Tân Lập, tỉnh Bình Phước", FULL]:
        for loc in locate(text):
            if loc["ward_norm"] is None:
                assert loc["ward_code"] is None
            if loc["district_norm"] is None and loc["admin_era"] == "legacy":
                assert loc["district_code"] is None


def test_links_do_not_cross_provinces():
    """'Châu Thành' là tên huyện ở nhiều tỉnh."""
    ward = {"province_key": "angiang", "district_key": "chauthanh"}
    dist = {"province_key": "travinh", "district_key": "chauthanh"}
    assert GZ.links([ward], "ward", [("district", [dist])]) == []
    same = {**dist, "province_key": "angiang"}
    assert GZ.links([ward], "ward", [("district", [same])]) == [ward]


class SlowTagger:
    def __init__(self, delay):
        self.delay = delay

    def spans(self, texts):
        time.sleep(self.delay)
        return [[] for _ in texts]


def test_concurrent_hybrid_does_not_leak_into_rule_engine():
    """Bản cũ gán đè EA.find_subspans: hai request chồng nhau là rò vĩnh viễn."""
    before = EA.find_subspans
    threads = [threading.Thread(target=NER.extract_hybrid, args=(["x Hà Nội"],),
                                kwargs={"tagger": SlowTagger(d)})
               for d in (0.1, 0.3)]
    for t in threads:
        t.start()
        assert EA.find_subspans is before
        time.sleep(0.03)
    for t in threads:
        t.join()
    assert EA.find_subspans is before


class FixedTagger:
    """Giả model: coi cả đoạn là một địa chỉ."""

    def spans(self, texts):
        return [[{"start": 0, "end": len(t)}] for t in texts]


def test_hybrid_reads_addresses_without_prefixes():
    text = "Quảng Hưng, Quảng Trạch, Quảng Bình"
    [loc] = NER.extract_hybrid([text], tagger=FixedTagger())["locations"]
    assert loc["value"] == text
    assert locate(text)[0]["ward"] is None

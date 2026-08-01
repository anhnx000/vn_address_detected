"""Smoke test chạy với service đang lên — dùng để nghiệm thu sau khi deploy.

    python tests/smoke_test.py                      # mặc định localhost:8000
    python tests/smoke_test.py http://10.0.0.5:8000

Chỉ cần thư viện chuẩn, không cần cài gì thêm ở máy chạy test.
"""

import json
import sys
import urllib.error
import urllib.request

HOST = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  -> {detail}" if detail else ""))


def get(path):
    with urllib.request.urlopen(f"{HOST}{path}", timeout=20) as r:
        return r.status, json.loads(r.read())


def post(path, payload, raw=False):
    req = urllib.request.Request(
        f"{HOST}{path}", method="POST",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
        return r.status, (body if raw else json.loads(body))


def main():
    print(f"\n[1] Service sống — {HOST}")
    try:
        st, h = get("/health")
    except Exception as e:
        print(f"  FAIL  không gọi được {HOST}/health: {e}")
        return 1
    check("GET /health trả 200", st == 200, str(st))
    check("status = ok", h.get("status") == "ok", str(h))

    print("\n[2] Thông tin danh mục hành chính")
    st, info = get("/v1/info")
    check("63 tỉnh (danh mục cũ)", info["n_provinces_legacy"] == 63,
          str(info["n_provinces_legacy"]))
    check("34 tỉnh (sau sáp nhập 2025)", info["n_provinces_2025"] == 34,
          str(info["n_provinces_2025"]))
    check("10.040 phường/xã cũ", info["n_wards_legacy"] == 10040,
          str(info["n_wards_legacy"]))
    check("mô tả đủ 5 status", len(info["statuses"]) == 5)

    print("\n[3] Trích xuất cơ bản")
    chunks = [
        "**[SOURCE]** news : The National Assembly Building at 1 Doc Lap "
        "Street will open this week.",
        "**[SOURCE]** mia : Nhà Quốc hội Việt Nam tọa lạc tại số 1 đường Độc "
        "Lập, phường Điện Biên, quận Ba Đình, Hà Nội.",
        "**[SOURCE]** local : Chi nhánh phía Nam đặt tại số 135 Nam Kỳ Khởi "
        "Nghĩa, phường Bến Nghé, Quận 1, TP.HCM.",
        "**[SOURCE]** youtube :  công  trình  này  xây  dựng  trong  5  năm\n"
        "{ts:42} \n và  đưa  vào  sử  dụng  từ  lâu.",
    ]
    st, res = post("/v1/extract", {"chunks_original": chunks})
    locs = res["locations"]
    check("tìm được 2 địa chỉ", len(locs) == 2, str(len(locs)))
    check("giữ nguyên văn 'TP.HCM'",
          any(l["province"] == "TP.HCM" for l in locs),
          str([l["province"] for l in locs]))
    check("chunk chỉ có tên đường không sinh địa chỉ",
          all(l["chunk_index"] != 0 for l in locs))
    check("chunk nhiễu youtube không sinh địa chỉ",
          all(l["chunk_index"] != 3 for l in locs))

    print("\n[4] Bất biến vị trí ký tự")
    bad = [l for l in locs
           if chunks[l["chunk_index"]][l["start_position"]:l["end_position"]]
           != l["value"]]
    check("chunk[start:end] == value", not bad, f"{len(bad)} lệch")

    print("\n[5] slim=true chỉ trả 8 trường")
    keys = set(locs[0])
    check("đúng 8 khoá", keys == {"ward", "value", "status", "district",
                                  "province", "chunk_index", "start_position",
                                  "end_position"}, str(sorted(keys)))

    print("\n[6] slim=false kèm chuẩn hoá + thời kỳ hành chính")
    st, res2 = post("/v1/extract", {
        "chunks_original": ["**[SOURCE]** t : Sau sáp nhập, trụ sở về xã Tam "
                            "Hợp, Tỉnh Nghệ An."],
        "options": {"slim": False}})
    l = res2["locations"][0]
    check("có admin_era", l.get("admin_era") in ("legacy", "from_2025"),
          str(l.get("admin_era")))
    check("địa chỉ sau sáp nhập -> from_2025", l["admin_era"] == "from_2025")
    check("không còn cấp huyện -> district = null", l["district"] is None)
    check("có mã hành chính + toạ độ",
          bool(l["province_code"]) and l["latitude"] is not None)

    print("\n[7] Địa chỉ trước sáp nhập vẫn tra đúng danh mục cũ")
    st, res3 = post("/v1/extract", {
        "chunks_original": ["**[SOURCE]** t : Trụ sở tại phường Điện Biên, "
                            "quận Ba Đình, Hà Nội."],
        "options": {"slim": False}})
    l3 = res3["locations"][0]
    check("admin_era = legacy", l3["admin_era"] == "legacy", str(l3["admin_era"]))
    check("giữ được cấp quận", l3["district_norm"] == "Quận Ba Đình",
          str(l3["district_norm"]))

    print("\n[8] Suy luận ngữ cảnh là tuỳ chọn, mặc định TẮT")
    st, a = post("/v1/extract", {"chunks_original": chunks})
    st, b = post("/v1/extract", {"chunks_original": chunks,
                                 "options": {"infer_context": True}})
    check("bật thì có thêm bản ghi",
          len(b["locations"]) > len(a["locations"]),
          f"{len(a['locations'])} -> {len(b['locations'])}")
    check("bản ghi suy luận mang status 'inferred'",
          any(x["status"] == "inferred" for x in b["locations"]))

    print("\n[9] Đầu vào biên")
    st, e = post("/v1/extract", {"chunks_original":
                                 ["**[SOURCE]** t : Hôm nay trời đẹp."]})
    check("không có địa chỉ -> danh sách rỗng", e["locations"] == [])
    try:
        post("/v1/extract", {"chunks_original": []})
        check("chunks rỗng -> lỗi 422", False, "không báo lỗi")
    except urllib.error.HTTPError as ex:
        check("chunks rỗng -> lỗi 422", ex.code == 422, str(ex.code))

    print("\n[10] Xuất Excel")
    st, blob = post("/v1/extract.xlsx", {"chunks_original": chunks}, raw=True)
    check("trả về file xlsx", blob[:2] == b"PK" and len(blob) > 4000,
          f"{len(blob)} byte")

    print("\n[11] Hai engine")
    st, info2 = get("/v1/info")
    has_model = info2.get("hybrid_available", False)
    check("/v1/info báo rõ image có model hay không",
          isinstance(has_model, bool), f"hybrid_available={has_model}")
    st, r_rule = post("/v1/extract", {"chunks_original": chunks})
    check("engine của /v1/extract là 'rule'",
          r_rule["meta"]["engine"] == "rule", r_rule["meta"]["engine"])

    hard = ["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, Quảng Hưng, "
            "Quảng Trạch, Quảng Bình."]
    st, r_h = post("/v1/extract", {"chunks_original": hard})
    got_rule = [l["value"] for l in r_h["locations"]]
    check("rule chỉ ra được tới cấp tỉnh với địa chỉ không tiền tố",
          got_rule == ["Quảng Bình"], str(got_rule))

    if has_model:
        try:
            st, r_hy = post("/v1/extract/hybrid", {"chunks_original": hard})
            got_hy = [l["value"] for l in r_hy["locations"]]
            check("engine của /v1/extract/hybrid là 'hybrid'",
                  r_hy["meta"]["engine"] == "hybrid", r_hy["meta"]["engine"])
            check("hybrid báo thiết bị model", bool(r_hy["meta"].get("device")),
                  str(r_hy["meta"].get("device")))
            check("hybrid bắt được đủ 3 cấp",
                  any("Quảng Hưng" in v and "Quảng Bình" in v for v in got_hy),
                  str(got_hy))
        except urllib.error.HTTPError as ex:
            check("gọi được /v1/extract/hybrid", False, f"HTTP {ex.code}")
    else:
        try:
            post("/v1/extract/hybrid", {"chunks_original": hard})
            check("image không model -> /v1/extract/hybrid trả 503", False,
                  "không báo lỗi")
        except urllib.error.HTTPError as ex:
            check("image không model -> /v1/extract/hybrid trả 503",
                  ex.code == 503, str(ex.code))

    print("\n[12] Chuyển địa chỉ cũ -> sau sáp nhập 2025")
    st, cv = post("/v1/convert", {"addresses": [
        "số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội",
        "59 nguyễn sỹ sách, p15, tan binh, hcm",
        "xã Tam Hợp, Tỉnh Nghệ An",
        "Hà Nội",
        "hôm nay trời đẹp"]})
    items = cv["items"]
    check("trả về đủ 5 dòng", len(items) == 5, str(len(items)))
    check("địa chỉ cũ -> converted",
          items[0]["status"] == "converted",
          items[0]["status"])
    check("bỏ cấp quận sau sáp nhập",
          items[0]["new"]["ward"] == "Phường Ba Đình",
          str(items[0]["new"]["ward"]))
    check("viết tắt/không dấu vẫn chuyển được",
          items[1]["status"] == "converted",
          items[1]["status"])
    check("địa chỉ vốn đã mới -> already_new",
          items[2]["status"] == "already_new",
          items[2]["status"])
    check("chỉ có tỉnh -> province_only",
          items[3]["status"] == "province_only", items[3]["status"])
    check("rác -> failed", items[4]["status"] == "failed",
          items[4]["status"])
    check("có mã hành chính mới",
          bool(items[1]["new"]["ward_code"]))

    st, cv2 = post("/v1/convert", {"chunks_original": [
        "**[SOURCE]** mia : Trụ sở tại phường Điện Biên, quận Ba Đình, Hà Nội."]})
    check("chuyển được địa chỉ trích từ văn bản thô",
          cv2["items"] and cv2["items"][0]["status"] == "converted",
          str([i["status"] for i in cv2["items"]]))
    check("giữ vị trí ký tự của địa chỉ gốc",
          cv2["items"][0].get("start_position") is not None)
    try:
        post("/v1/convert", {})
        check("thiếu cả hai đầu vào -> 422", False, "không báo lỗi")
    except urllib.error.HTTPError as ex:
        check("thiếu cả hai đầu vào -> 422", ex.code == 422, str(ex.code))

    print("\n[13] Trích xuất + chuyển đổi trong 1 lượt gọi")
    st, ec = post("/v1/extract_and_convert", {"chunks_original": [
        "**[SOURCE]** mia : Nhà Quốc hội tọa lạc tại số 1 đường Độc Lập, "
        "phường Điện Biên, quận Ba Đình, Hà Nội.",
        "**[SOURCE]** vnn : Chợ Bến Thành nằm tại phường Bến Thành, Quận 1, "
        "Thành phố Hồ Chí Minh.",
        "**[SOURCE]** t : Sau sáp nhập, trụ sở về xã Tam Hợp, Tỉnh Nghệ An.",
        "**[SOURCE]** news : Bản tin không có địa chỉ nào cả.",
    ]})
    ecitems = ec["items"]
    check("bỏ qua chunk không có địa chỉ", len(ecitems) == 3, str(len(ecitems)))
    check("mỗi item có cả old lẫn new",
          all(it.get("old") and it.get("new") is not None
              for it in ecitems if it["convert_status"] != "failed"),
          str([it["convert_status"] for it in ecitems]))
    check("old giữ đúng vị trí ký tự của văn bản gốc",
          all("start_position" in it["old"] for it in ecitems))
    check("bỏ cấp quận sau sáp nhập trong new",
          any(it["new"]["ward"] == "Phường Ba Đình" for it in ecitems),
          str([it["new"]["ward"] for it in ecitems]))
    check("địa chỉ vốn đã mới -> already_new",
          any(it["convert_status"] == "already_new" for it in ecitems),
          str([it["convert_status"] for it in ecitems]))
    check("có cờ ward_ambiguous (đơn vị cũ bị tách khi sáp nhập)",
          any("ward_ambiguous" in it["new"] for it in ecitems))

    st, ec2 = post("/v1/extract_and_convert", {
        "chunks_original": ["**[SOURCE]** t : Hộ khẩu thường trú: Hà Nội."],
        "options": {"only_converted": False}})
    check("không lọc -> còn dòng province_only",
          any(it["convert_status"] == "province_only" for it in ec2["items"]),
          str([it["convert_status"] for it in ec2["items"]]))
    st, ec3 = post("/v1/extract_and_convert", {
        "chunks_original": ["**[SOURCE]** t : Hộ khẩu thường trú: Hà Nội."],
        "options": {"only_converted": True}})
    check("only_converted=true lọc bỏ province_only",
          not any(it["convert_status"] == "province_only" for it in ec3["items"]),
          str([it["convert_status"] for it in ec3["items"]]))
    try:
        post("/v1/extract_and_convert", {"chunks_original": []})
        check("chunks rỗng -> 422", False, "không báo lỗi")
    except urllib.error.HTTPError as ex:
        check("chunks rỗng -> 422", ex.code == 422, str(ex.code))

    print("\n[14] Biến thể /hybrid của convert + extract_and_convert")
    hard = ["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, "
            "Quảng Hưng, Quảng Trạch, Quảng Bình."]
    if info.get("hybrid_available"):
        st, cvh = post("/v1/convert/hybrid", {"chunks_original": hard})
        check("engine của /v1/convert/hybrid là 'hybrid'",
              cvh["meta"]["engine"] == "hybrid",
              cvh["meta"]["engine"])
        check("convert/hybrid bắt được địa chỉ không tiền tố",
              any(i["status"] in ("converted", "already_new")
                  for i in cvh["items"]),
              str([i["status"] for i in cvh["items"]]))
        st, ech = post("/v1/extract_and_convert/hybrid",
                       {"chunks_original": hard})
        check("engine của /v1/extract_and_convert/hybrid là 'hybrid'",
              ech["meta"]["engine"] == "hybrid",
              ech["meta"]["engine"])
        check("extract_and_convert/hybrid có cả old lẫn new",
              ech["items"] and ech["items"][0].get("old")
              and ech["items"][0].get("new") is not None)
    else:
        for path in ("/v1/convert/hybrid", "/v1/extract_and_convert/hybrid"):
            try:
                post(path, {"chunks_original": hard})
                check(f"image không model -> {path} trả 503", False,
                      "không báo lỗi")
            except urllib.error.HTTPError as ex:
                check(f"image không model -> {path} trả 503",
                      ex.code == 503, str(ex.code))
        try:
            post("/v1/extract/hybrid.xlsx", {"chunks_original": hard},
                 raw=True)
            check("image không model -> /v1/extract/hybrid.xlsx trả 503",
                  False, "không báo lỗi")
        except urllib.error.HTTPError as ex:
            check("image không model -> /v1/extract/hybrid.xlsx trả 503",
                  ex.code == 503, str(ex.code))

    print("\n[15] Tài liệu và giao diện")
    for path in ("/docs", "/openapi.json", "/ui/"):
        try:
            with urllib.request.urlopen(f"{HOST}{path}", timeout=20) as r:
                check(f"GET {path}", r.status == 200, str(r.status))
        except Exception as ex:
            check(f"GET {path}", False, str(ex))

    print(f"\n{'='*58}\n{len(PASS)} pass, {len(FAIL)} fail")
    if FAIL:
        print("FAIL:", ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

"""Nhánh lai: dùng model NER làm nguồn ứng viên bổ sung cho bộ luật.

Vì sao cần
----------
Bộ luật nhận diện theo tiền tố cấp ("phường X", "quận Y"). Địa chỉ viết KHÔNG
tiền tố — "Quảng Hưng, Quảng Trạch, Quảng Bình" — rất phổ biến trong biểu mẫu,
đơn hàng, danh bạ, nhưng bộ luật cố tình bỏ qua tên phường/quận trần: nếu nhận
thì "Ba Đình Square", "hồ Hoàn Kiếm" cũng thành địa chỉ.

Model cung cấp đúng tín hiệu còn thiếu: "chỗ này là địa chỉ". Nó KHÔNG được tự
quyết — mọi span nó đề xuất vẫn phải qua bộ lọc danh mục như nhánh luật, cộng
thêm một kiểm tra nữa ở dưới.

Lọc theo phả hệ
---------------
Chỉ nhận span do model đề xuất nếu nó **ghép được** với một đơn vị đã nhận ở
gần đó theo đúng quan hệ trong danh mục: phường phải thuộc quận đó, quận phải
thuộc tỉnh đó. Không có ràng buộc này thì mọi danh từ riêng trùng tên một xã
nào đó trong 10.040 xã đều lọt.
"""

from __future__ import annotations

import os
import threading

from . import extractor as EA
from . import gazetteer as GZ
from . import weights as W

# Tên thư mục con dưới WEIGHT_DIR, path tuyệt đối, hoặc HF hub id.
# Path thật sự được resolve bởi weights.resolve_ner_model().
DEFAULT_MODEL = os.getenv("NER_MODEL", W.DEFAULT_NER_FOLDER)
LABELS = ["address", "ward", "district", "province", "city", "location"]
LINK_WINDOW = 60          # ký tự tối đa giữa hai cấp để coi là cùng một địa chỉ
MIN_NAME_LEN = 4          # tên quá ngắn thì bỏ, tránh khớp lung tung

_lock = threading.Lock()
_tagger = None
_load_error: str | None = None


def available() -> bool:
    """Có cài thư viện model trong image này không."""
    try:
        import gliner  # noqa: F401
        import torch  # noqa: F401
    except Exception:
        return False
    return True


def get_tagger(model_name: str | None = None, device: str = "auto"):
    """Nạp model một lần từ ``WEIGHT_DIR`` (thread-safe).

    Path mặc định: ``$WEIGHT_DIR/gliner_multi-v2.1``. Ghi đè bằng
    ``NER_MODEL_DIR`` / ``NER_MODEL`` — xem ``weights.py``.
    """
    global _tagger, _load_error
    if _tagger is not None:
        return _tagger
    with _lock:
        if _tagger is None:
            path = model_name or W.resolve_ner_model()
            _tagger = EA.GlinerTagger(path, device, labels=LABELS,
                                      threshold=0.3)
    return _tagger


# ------------------------------------------------------------ đề xuất span


def _candidates_in(frag: str, offset: int):
    """Mọi cụm trong đoạn model chỉ ra mà tra được trong danh mục.

    Trả về TẤT CẢ các cấp khớp chứ không lấy cấp đầu tiên rồi dừng: rất nhiều
    tên vừa là xã ở tỉnh này vừa là huyện ở tỉnh khác ('Quảng Trạch'). Chọn cấp
    nào là việc của bộ lọc phả hệ ở dưới, nó có ngữ cảnh để quyết định.
    """
    flat = GZ.fold(frag)
    out = []
    for m in GZ.NAME_TOKEN.finditer(flat):
        for level in ("ward", "district", "province"):
            end, hits = GZ.match_after_prefix(flat, m.start(), level)
            if hits and end - m.start() >= MIN_NAME_LEN:
                out.append((offset + m.start(), offset + end, level,
                            frag[m.start():end], [h for _, h in hits]))
    return out


def _linked(entries, level, anchors):
    """Ứng viên có ghép được với một đơn vị đã nhận ở gần không."""
    for a_level, a_entries in anchors:
        if a_level == level:
            continue
        for e in entries:
            for a in a_entries:
                if level == "ward" and a_level == "district":
                    if e["district_key"] and e["district_key"] == a["district_key"]:
                        return True
                elif level == "ward" and a_level == "province":
                    if e["province_key"] == a["province_key"]:
                        return True
                elif level == "district" and a_level == "province":
                    if e["province_key"] == a["province_key"]:
                        return True
                elif level == "district" and a_level == "ward":
                    if e["district_key"] and e["district_key"] == a["district_key"]:
                        return True
                elif level == "province":
                    if e["province_key"] == a["province_key"]:
                        return True
    return False


def ner_subspans(text: str, tagger, existing):
    """SubSpan bổ sung từ model, đã qua lọc danh mục + lọc phả hệ."""
    ents = tagger.spans([text])[0]
    if not ents:
        return []

    # SPAN_PATTERNS có thể để kind='city' (TP./thành phố); resolve trước khi
    # tra INDEX_OF (chỉ có ward/district/province).
    existing = EA.resolve_cities(list(existing))

    # neo: các đơn vị bộ luật đã nhận, kèm bản ghi danh mục tương ứng
    anchors = []
    for s in existing:
        if s.kind not in ("ward", "district", "province"):
            continue
        hits = GZ.lookup(s.kind, GZ._TYPE_WORD.sub("", GZ.fold(s.text)))
        if hits:
            anchors.append((s.start, s.end, s.kind, hits))

    out, taken = [], set()
    # nhiều lượt: cấp nhận được ở lượt trước thành neo cho lượt sau, nên
    # "Quảng Hưng, Quảng Trạch, Quảng Bình" nhận dần từ tỉnh -> huyện -> xã
    for _ in range(3):
        added = False
        for ent in ents:
            for st, en, level, frag, entries in _candidates_in(
                    text[ent["start"]:ent["end"]], ent["start"]):
                if (st, en) in taken:
                    continue
                if any(a.start <= st < a.end or st <= a.start < en
                       for a in existing):
                    continue
                near = [(lv, hits) for a_st, a_en, lv, hits in anchors
                        if abs(a_st - en) <= LINK_WINDOW
                        or abs(st - a_en) <= LINK_WINDOW]
                near += [(o.kind, GZ.lookup(o.kind, GZ.fold(o.text)))
                         for o in out
                         if abs(o.end - st) <= LINK_WINDOW
                         or abs(st - o.end) <= LINK_WINDOW]
                if not _linked(entries, level, near):
                    continue
                out.append(EA.SubSpan(st, en, level, frag))
                taken.add((st, en))
                anchors.append((st, en, level, entries))
                added = True
        if not added:
            break
    return out


# ------------------------------------------------------------------- API


def extract_hybrid(chunks, infer_context=False, tagger=None):
    """Như extractor.extract nhưng bổ sung ứng viên từ model."""
    tagger = tagger or get_tagger()
    original = EA.find_subspans

    def patched(text):
        subs = original(text)
        subs.extend(ner_subspans(text, tagger, subs))
        subs.sort(key=lambda s: (s.start, -(s.end - s.start)))
        # bỏ span lồng nhau sau khi trộn hai nguồn
        kept = []
        for s in subs:
            if any(k.start <= s.start and s.end <= k.end and k is not s
                   for k in subs if (k.end - k.start) > (s.end - s.start)):
                continue
            if kept and kept[-1].start == s.start and kept[-1].end == s.end:
                continue
            kept.append(s)
        return kept

    EA.find_subspans = patched
    try:
        return EA.extract(chunks, infer_context=infer_context)
    finally:
        EA.find_subspans = original

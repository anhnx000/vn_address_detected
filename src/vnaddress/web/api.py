"""API trích xuất địa chỉ Việt Nam.

    POST /v1/extract                    JSON -> JSON (luật + danh mục)
    POST /v1/extract/hybrid             JSON -> JSON + model NER
    POST /v1/convert                    JSON -> JSON, ánh xạ cũ -> sau sáp nhập 2025
    POST /v1/convert/hybrid             như trên, trích từ văn bản bằng NER
    POST /v1/extract_and_convert        trích xuất + chuyển đổi, 1 lượt (luật)
    POST /v1/extract_and_convert/hybrid như trên + model NER
    POST /v1/extract.xlsx               JSON -> Excel (luật)
    POST /v1/extract/hybrid.xlsx        JSON -> Excel + model NER
    GET  /health            kiểm tra sống
    GET  /v1/info           quy mô danh mục + ý nghĩa status
    GET  /docs              OpenAPI (Swagger UI)
    GET  /ui                giao diện tự kiểm thử
"""

from __future__ import annotations

import io
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import ORJSONResponse, RedirectResponse, StreamingResponse

from .. import extractor as EA
from ..schemas import (ConvertItem, ConvertRequest, ConvertResponse,
                      ExtractConvertItem, ExtractConvertRequest,
                      ExtractConvertResponse, ExtractRequest, ExtractResponse,
                      Health, Info, Location, Meta, NewUnit)

VERSION = "1.5.0"
ENGINE = "regex + gazetteer (vietnamadminunits)"
ENGINE_HYBRID = "regex + gazetteer + GLiNER (ứng viên bổ sung)"
ENGINE_CONVERT = "bảng ánh xạ 2025 (vietnamadminunits)"

MAX_CHUNKS = 5_000
MAX_CHARS = 20_000_000

STATUS_DOC = {
    "ok": "Có phường/xã và tra được trong danh mục hành chính. Dùng được ngay.",
    "partial": "Chỉ tới cấp tỉnh hoặc huyện, văn bản không nói cấp dưới.",
    "ambiguous": "Có tên phường nhưng không đủ thông tin định vị "
                 "(vd 'phường 1' có ở rất nhiều tỉnh).",
    "not_found": "Ghi đủ cấp nhưng danh mục không có đơn vị này.",
    "inferred": "Phường/quận suy ra từ ngữ cảnh tài liệu, KHÔNG có trong câu "
                "gốc. Chỉ xuất hiện khi bật options.infer_context.",
}

NOTES = [
    "Bất biến: chunks_original[chunk_index][start_position:end_position] == value.",
    "ward/district/province giữ NGUYÊN VĂN cách viết trong nguồn "
    "('TP.HCM', 'tỉnh Quảng Nam', 'Quận 1'); dạng chuẩn hoá ở các trường *_norm.",
    "Việt Nam bỏ cấp quận/huyện từ 1/7/2025. Địa chỉ sau sáp nhập có "
    "district = null; xem admin_era để biết khớp danh mục nào.",
    "Chịu được: không dấu, viết thường/VIẾT HOA toàn bộ, viết tắt P./Q./TX., "
    "ngoặc chú thích chen giữa, hậu tố tiếng Anh, thứ tự đảo ngược.",
    "/v1/extract KHÔNG bắt địa chỉ viết không có tiền tố cấp "
    "('Quảng Hưng, Quảng Trạch, Quảng Bình') — loại đó dùng /v1/extract/hybrid.",
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Nạp sẵn danh mục + bảng ánh xạ để request ĐẦU TIÊN không phải chờ.

    Không warm thì request đầu của /v1/extract mất ~300 ms và của /v1/convert
    mất ~1.600 ms chỉ để nạp dữ liệu — đủ để trượt timeout của health check
    hoặc của bên gọi.
    """
    t0 = time.perf_counter()
    EA.extract(["**[SOURCE]** t : Trụ sở tại phường Điện Biên, "
                "quận Ba Đình, Hà Nội."])
    try:
        from .. import converter as CV

        CV.convert_one("phường Điện Biên, quận Ba Đình, Hà Nội")
    except Exception:
        pass
    print(f"[warmup] nạp danh mục xong sau {(time.perf_counter()-t0)*1000:.0f} ms")
    yield


app = FastAPI(
    title="Vietnam Address Extraction API",
    version=VERSION,
    lifespan=lifespan,
    # orjson xuất UTF-8 thô, không escape "phường" thành "ư..."
    default_response_class=ORJSONResponse,
    description=(
        "Trích xuất địa chỉ hành chính Việt Nam từ văn bản hỗn hợp Việt/Anh.\n\n"
        "Output **span-faithful**: mỗi kết quả trỏ về đúng một đoạn trong văn "
        "bản gốc nên luôn truy ngược được. Quyết định do regex tiền tố + "
        "gazetteer hành chính, không dùng LLM."
    ),
)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/ui")


@app.get("/health", response_model=Health, tags=["system"])
def health():
    return Health(status="ok", version=VERSION, engine=ENGINE)


def _hybrid_available() -> bool:
    """Image này có kèm thư viện model cho /v1/extract/hybrid không."""
    try:
        from .. import ner

        return ner.available()
    except Exception:
        return False


@app.get("/v1/info", response_model=Info, tags=["system"])
def info():
    from vietnamadminunits.database import query

    from .. import weights as W

    def count(sql):
        try:
            return query(sql)[0]["c"]
        except Exception:
            return -1

    w = W.describe()
    return Info(
        version=VERSION,
        engine=ENGINE,
        n_provinces_legacy=count(
            "SELECT COUNT(DISTINCT province) c FROM admin_units_legacy"),
        n_districts_legacy=count(
            "SELECT COUNT(DISTINCT district) c FROM admin_units_legacy"),
        n_wards_legacy=count("SELECT COUNT(*) c FROM admin_units_legacy"),
        n_provinces_2025=count(
            "SELECT COUNT(DISTINCT province) c FROM admin_units"),
        n_wards_2025=count("SELECT COUNT(*) c FROM admin_units"),
        statuses=STATUS_DOC,
        notes=NOTES,
        hybrid_available=_hybrid_available(),
        weight_dir=w["weight_dir"],
        ner_model=w["ner_model"] if isinstance(w["ner_model"], str) else None,
    )


def _guard(chunks):
    if not chunks:
        raise HTTPException(422, "chunks_original rỗng.")
    if len(chunks) > MAX_CHUNKS:
        raise HTTPException(413, f"Tối đa {MAX_CHUNKS} đoạn mỗi lần gọi.")
    n_chars = sum(len(c) for c in chunks)
    if n_chars > MAX_CHARS:
        raise HTTPException(413, f"Tối đa {MAX_CHARS:,} ký tự mỗi lần gọi.")
    return n_chars


def _require_model(path_hint: str):
    """Trả về tagger, hoặc 503 kèm hướng dẫn nếu image không có model."""
    from .. import ner

    if not ner.available():
        raise HTTPException(
            503,
            f"Image này không có thư viện model. Dùng {path_hint} (bản luật), "
            "hoặc build lại với --build-arg VARIANT=ner và mount weight vào "
            "/srv/weight.")
    try:
        return ner, ner.get_tagger()
    except Exception as e:
        raise HTTPException(503, f"Không nạp được model: {e}")


def _extract_locs(chunks, infer_context: bool, hybrid: bool,
                  path_hint: str = "/v1/extract"):
    """Trích xuất bằng engine đã chọn. Trả về (locations, device)."""
    if not hybrid:
        return EA.extract(chunks, infer_context=infer_context)["locations"], None
    ner, tagger = _require_model(path_hint)
    locs = ner.extract_hybrid(chunks, infer_context=infer_context,
                              tagger=tagger)["locations"]
    return locs, tagger.device


def _run(req: ExtractRequest, hybrid: bool = False,
         path_hint: str = "/v1/extract"):
    chunks = req.chunks_original
    n_chars = _guard(chunks)

    t0 = time.perf_counter()
    locs, device = _extract_locs(
        chunks, req.options.infer_context, hybrid, path_hint=path_hint)
    elapsed = (time.perf_counter() - t0) * 1000
    payload = EA.slim(locs) if req.options.slim else locs
    return chunks, locs, payload, n_chars, elapsed, device


def _response(chunks, locs, payload, n_chars, elapsed, device, hybrid):
    return ExtractResponse(
        locations=[Location(**p) for p in payload],
        meta=Meta(n_chunks=len(chunks), n_chars=n_chars,
                  n_locations=len(locs), elapsed_ms=round(elapsed, 3),
                  engine="hybrid" if hybrid else "rule",
                  engine_detail=(ENGINE_HYBRID if hybrid else ENGINE),
                  device=device),
    )


@app.post("/v1/extract", response_model=ExtractResponse, tags=["extract"],
          summary="Trích xuất bằng luật + danh mục (nhanh, chính xác cao)",
          # với slim=true chỉ 8 trường được set -> không trả về 12 trường null thừa
          response_model_exclude_unset=True)
def extract(req: ExtractRequest):
    """Chỉ dùng luật tiền tố + tra danh mục hành chính. **Không** dùng model.

    Dùng endpoint này cho phần lớn nhu cầu: ~1 ms/tài liệu, precision 1.000
    trên toàn bộ bộ đo có đáp án, không cần GPU.

    Không bắt được địa chỉ viết **không có tiền tố cấp**
    (`Quảng Hưng, Quảng Trạch, Quảng Bình`) — loại đó dùng `/v1/extract/hybrid`.
    """
    return _response(*_run(req, hybrid=False), hybrid=False)


@app.post("/v1/extract/hybrid", response_model=ExtractResponse,
          tags=["extract"],
          summary="Luật + danh mục + model NER (recall cao hơn, chậm hơn nhiều)",
          response_model_exclude_unset=True)
def extract_hybrid(req: ExtractRequest):
    """Thêm model NER làm nguồn ứng viên, model tự nạp ở lần gọi đầu.

    Model **không được tự quyết**: mọi span nó đề xuất vẫn phải tra được trong
    danh mục hành chính, và phải ghép được theo quan hệ phường-quận-tỉnh với
    một đơn vị đã nhận ở gần đó. Nhờ vậy precision không giảm.

    Đo trên 120 tài liệu khó (địa chỉ không có tiền tố cấp):

    | | luật | lai |
    |---|---|---|
    | số cấp bắt được | 121/280 | 190/280 |
    | số case bắt trọn | 18/120 | 54/120 |
    | false positive | 0 | 0 |
    | thời gian trên GPU | 370 ms | 3.952 ms (33 ms/tài liệu) |
    | thời gian trên CPU | 194 ms | 97.850 ms |

    Trên GPU chỉ chậm hơn ~11×, dùng được cho production. Trên CPU chậm ~500×.
    `--device auto` tự chọn GPU khi có. Trả `503` nếu image không kèm model.
    """
    return _response(*_run(req, hybrid=True), hybrid=True)


CONVERT_DOC = """Ánh xạ 63 tỉnh / 3 cấp → 34 tỉnh / 2 cấp.

    Nhận `addresses` (chuỗi địa chỉ có sẵn) và/hoặc `chunks_original` (văn bản
    thô — hệ tự trích xuất rồi chuyển). Mỗi dòng có `status` riêng để bên gọi
    biết dòng nào dùng được ngay:

    | status | nghĩa |
    |---|---|
    | `converted` | đổi thành công từ đơn vị cũ sang đơn vị mới |
    | `already_new` | đầu vào vốn đã theo đơn vị mới; kết quả là bản chuẩn hoá |
    | `province_only` | chỉ ra được cấp tỉnh, thiếu hoặc không tra được phường/xã |
    | `failed` | không tra được trong bảng ánh xạ |

    Bảng ánh xạ lấy từ `vietnamadminunits`. Lưu ý: hàm chuyển đổi của thư viện
    KHÔNG báo lỗi khi tra không ra, nên `status` ở đây do service tự phân loại.

    `new.ward_ambiguous = true` khi đơn vị CŨ đã bị **tách** thành nhiều
    phường/xã MỚI theo ranh giới đường/số nhà (~4,7% đơn vị cũ). Trường hợp
    này thư viện luôn trả về phương án mặc định bất kể có truyền street hay
    không — nên đối chiếu thủ công nếu địa chỉ nằm gần ranh giới.
    """


def _run_convert(req: ConvertRequest, hybrid: bool = False):
    """Chạy convert. `hybrid=True` dùng NER khi trích từ `chunks_original`."""
    from .. import converter as CV

    chunks = req.chunks_original
    if not req.addresses and not chunks:
        raise HTTPException(422, "Cần ít nhất một trong hai: addresses "
                                 "hoặc chunks_original.")
    n_chars = _guard(chunks) if chunks else 0
    n_chars += sum(len(a) for a in req.addresses)
    if len(req.addresses) > MAX_CHUNKS:
        raise HTTPException(413, f"Tối đa {MAX_CHUNKS} địa chỉ mỗi lần gọi.")

    device = None
    extract_fn = None
    if hybrid and chunks:
        ner, tagger = _require_model("/v1/convert")
        device = tagger.device
        extract_fn = (lambda ch, _ner=ner, _t=tagger:
                      _ner.extract_hybrid(ch, tagger=_t)["locations"])

    t0 = time.perf_counter()
    items = CV.convert_batch(req.addresses, chunks, req.keep_street,
                             extract_fn=extract_fn)
    elapsed = (time.perf_counter() - t0) * 1000

    detail = ENGINE_CONVERT
    if hybrid:
        detail = ENGINE_HYBRID + " -> " + ENGINE_CONVERT
    return ConvertResponse(
        items=[ConvertItem(**it) for it in items],
        meta=Meta(n_chunks=len(chunks), n_chars=n_chars,
                  n_locations=sum(1 for i in items
                                  if i["status"] in ("converted", "already_new")),
                  elapsed_ms=round(elapsed, 3),
                  engine="hybrid" if hybrid else "rule",
                  engine_detail=detail, device=device),
    )


@app.post("/v1/convert", response_model=ConvertResponse, tags=["convert"],
          summary="Ánh xạ địa chỉ cũ -> sau sáp nhập 2025 (luật + danh mục)",
          response_model_exclude_none=True,
          description=CONVERT_DOC)
def convert(req: ConvertRequest):
    """Trích từ `chunks_original` bằng luật + danh mục (nhanh).

    Địa chỉ viết **không có tiền tố cấp** nên dùng `/v1/convert/hybrid`.
    """
    return _run_convert(req, hybrid=False)


@app.post("/v1/convert/hybrid", response_model=ConvertResponse, tags=["convert"],
          summary="Ánh xạ cũ -> mới; trích từ văn bản bằng luật + NER",
          response_model_exclude_none=True,
          description=CONVERT_DOC)
def convert_hybrid(req: ConvertRequest):
    """Giống `/v1/convert`, nhưng khi có `chunks_original` thì trích bằng NER.

    Phần `addresses` (chuỗi địa chỉ có sẵn) xử lý giống bản luật — NER chỉ
    giúp khi phải tự tìm địa chỉ trong văn bản thô. Trả `503` nếu image không
    kèm model.
    """
    return _run_convert(req, hybrid=True)


def _run_extract_and_convert(req: ExtractConvertRequest, hybrid: bool = False):
    """Trích xuất rồi chuyển đổi. `hybrid` có thể bị ghi đè bởi options.engine."""
    from .. import converter as CV

    chunks = req.chunks_original
    n_chars = _guard(chunks)
    # options.engine giữ tương thích ngược; path /hybrid luôn force hybrid
    if req.options.engine == "hybrid":
        hybrid = True

    t0 = time.perf_counter()
    locs, device = _extract_locs(
        chunks, req.options.infer_context, hybrid,
        path_hint="/v1/extract_and_convert")
    converted = CV.convert_extracted(locs, req.options.keep_street)
    elapsed = (time.perf_counter() - t0) * 1000

    old_payload = EA.slim(locs) if req.options.slim else locs
    items = []
    for old_p, conv in zip(old_payload, converted):
        if (req.options.only_converted
                and conv["status"] not in ("converted", "already_new")):
            continue
        items.append(ExtractConvertItem(
            old=Location(**old_p),
            new=NewUnit(**conv["new"]) if conv.get("new") else None,
            convert_status=conv["status"],
            note=conv.get("note"),
        ))

    n_converted = sum(1 for it in items
                      if it.convert_status in ("converted", "already_new"))
    return ExtractConvertResponse(
        items=items,
        meta=Meta(n_chunks=len(chunks), n_chars=n_chars,
                  n_locations=n_converted, elapsed_ms=round(elapsed, 3),
                  engine="hybrid" if hybrid else "rule",
                  engine_detail=(ENGINE_HYBRID if hybrid else ENGINE)
                                + " -> " + ENGINE_CONVERT,
                  device=device),
    )


EXTRACT_CONVERT_DOC = """Gộp trích xuất rồi `/v1/convert` thành một request.

    Mỗi phần tử trong `items` có:
      - `old`: địa chỉ ĐÚNG NHƯ trích ra từ văn bản (verbatim, kèm vị trí ký tự)
      - `new`: dạng sau sáp nhập 1/7/2025 (`null` nếu `convert_status = failed`)
      - `convert_status`: `converted` / `already_new` / `province_only` / `failed`

    `options.only_converted = true` để lược bớt các dòng `province_only` /
    `failed` — dùng khi chỉ cần địa chỉ ghi thẳng vào hệ đích.
    """


@app.post("/v1/extract_and_convert", response_model=ExtractConvertResponse,
          tags=["extract", "convert"],
          summary="Trích xuất + chuyển đổi 1 lượt (luật + danh mục)",
          response_model_exclude_none=True,
          description=EXTRACT_CONVERT_DOC)
def extract_and_convert(req: ExtractConvertRequest):
    """Engine luật. Địa chỉ không tiền tố cấp dùng `/v1/extract_and_convert/hybrid`.

    Vẫn chấp nhận `options.engine = "hybrid"` để tương thích ngược.
    """
    return _run_extract_and_convert(req, hybrid=False)


@app.post("/v1/extract_and_convert/hybrid",
          response_model=ExtractConvertResponse,
          tags=["extract", "convert"],
          summary="Trích xuất + chuyển đổi 1 lượt (luật + NER)",
          response_model_exclude_none=True,
          description=EXTRACT_CONVERT_DOC)
def extract_and_convert_hybrid(req: ExtractConvertRequest):
    """Thêm model NER khi trích xuất. Trả `503` nếu image không kèm model."""
    return _run_extract_and_convert(req, hybrid=True)


def _xlsx_response(req: ExtractRequest, hybrid: bool = False):
    from ..report import build_workbook

    chunks, locs, *_ = _run(req, hybrid=hybrid)
    wb = build_workbook(chunks, locs)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers={"Content-Disposition":
                 'attachment; filename="bao_cao_dia_chi.xlsx"'},
    )


@app.post("/v1/extract.xlsx", tags=["extract"],
          response_class=StreamingResponse,
          summary="Xuất Excel (luật + danh mục)",
          responses={200: {"content": {"application/vnd.openxmlformats-"
                                       "officedocument.spreadsheetml.sheet": {}}}})
def extract_xlsx(req: ExtractRequest):
    """Trả về file Excel diễn giải kết quả cho người không kỹ thuật."""
    return _xlsx_response(req, hybrid=False)


@app.post("/v1/extract/hybrid.xlsx", tags=["extract"],
          response_class=StreamingResponse,
          summary="Xuất Excel (luật + NER)",
          responses={200: {"content": {"application/vnd.openxmlformats-"
                                       "officedocument.spreadsheetml.sheet": {}}}})
def extract_hybrid_xlsx(req: ExtractRequest):
    """Excel từ engine lai. Trả `503` nếu image không kèm model."""
    return _xlsx_response(req, hybrid=True)

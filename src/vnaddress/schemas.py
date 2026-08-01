"""Hợp đồng dữ liệu vào/ra của API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["ok", "partial", "ambiguous", "not_found", "inferred"]
Era = Literal["legacy", "from_2025"]


class ExtractOptions(BaseModel):
    infer_context: bool = Field(
        False,
        description="Gán tên đường vào phường/quận suy ra từ ngữ cảnh tài "
                    "liệu. Là SUY LUẬN, có thể sai — bản ghi sinh thêm mang "
                    "status='inferred'.",
    )
    slim: bool = Field(
        True,
        description="True: chỉ 8 trường cốt lõi. False: kèm tên chuẩn hoá, "
                    "mã hành chính, toạ độ, thời kỳ hành chính.",
    )


class ExtractRequest(BaseModel):
    chunks_original: list[str] = Field(
        ...,
        description="Các đoạn văn bản nguồn. Giữ NGUYÊN VĂN, không làm sạch "
                    "trước — mọi thao tác làm sạch đều phá vị trí ký tự.",
        examples=[[
            "**[SOURCE]** news : The National Assembly Building at 1 Doc Lap "
            "Street will open to visitors this week.",
            "**[SOURCE]** mia : Nhà Quốc hội Việt Nam tọa lạc tại số 1 đường "
            "Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội.",
        ]],
    )
    options: ExtractOptions = ExtractOptions()


class Location(BaseModel):
    ward: str | None = Field(None, description="Phường/xã, nguyên văn nguồn")
    value: str = Field(..., description="Địa chỉ hành chính, nguyên văn nguồn")
    status: Status
    district: str | None = Field(None, description="Quận/huyện, nguyên văn")
    province: str | None = Field(None, description="Tỉnh/TP, nguyên văn")
    chunk_index: int = Field(..., description="Đoạn thứ mấy, đánh số từ 0")
    start_position: int = Field(..., description="Vị trí ký tự bắt đầu")
    end_position: int = Field(..., description="Vị trí ký tự kết thúc")

    # chỉ có khi options.slim = false
    admin_era: Era | None = Field(
        None, description="Khớp danh mục trước hay sau sáp nhập 1/7/2025")
    ward_norm: str | None = None
    district_norm: str | None = None
    province_norm: str | None = None
    province_code: str | None = None
    district_code: str | None = None
    ward_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    street: str | None = None
    inferred_admin: bool | None = None


class Meta(BaseModel):
    n_chunks: int
    n_chars: int
    n_locations: int
    elapsed_ms: float
    engine: Literal["rule", "hybrid"] = Field(
        ..., description="'rule' = luật + gazetteer. 'hybrid' = thêm model NER.")
    engine_detail: str
    device: str | None = Field(
        None, description="Thiết bị model chạy trên đó (chỉ có ở engine hybrid)")


class ExtractResponse(BaseModel):
    locations: list[Location]
    meta: Meta


# ------------------------------------------------- chuyển đổi cũ -> mới


class ConvertRequest(BaseModel):
    """Chuyển địa chỉ theo đơn vị hành chính CŨ sang đơn vị SAU sáp nhập 1/7/2025.

    Đưa vào một trong hai (hoặc cả hai):
      - `addresses`: các chuỗi địa chỉ có sẵn
      - `chunks_original`: văn bản thô, hệ tự trích xuất địa chỉ rồi chuyển
    """

    addresses: list[str] = Field(
        default_factory=list,
        description="Địa chỉ cũ. Dạng tốt nhất: '(đường), phường, quận, tỉnh'.",
        examples=[["số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội",
                   "59 nguyễn sỹ sách, p15, tan binh, hcm"]],
    )
    chunks_original: list[str] = Field(
        default_factory=list,
        description="Văn bản thô; hệ trích xuất địa chỉ rồi chuyển đổi.",
    )
    keep_street: bool = Field(
        True, description="Giữ phần số nhà + tên đường trong địa chỉ mới.")


class NewUnit(BaseModel):
    ward: str | None = Field(None, description="Phường/xã/đặc khu SAU sáp nhập")
    province: str | None = Field(None, description="Tỉnh/TP SAU sáp nhập")
    short_ward: str | None = None
    short_province: str | None = None
    ward_code: str | None = None
    province_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    street: str | None = None
    full_address: str | None = Field(
        None, description="Chuỗi ghép sẵn để ghi vào hệ thống đích")
    ward_ambiguous: bool = Field(
        False,
        description="True: đơn vị CŨ này đã bị TÁCH thành nhiều phường/xã "
                    "MỚI (ranh giới theo đường/số nhà, ~4,7% đơn vị cũ rơi "
                    "vào trường hợp này). Kết quả trên là phương án MẶC ĐỊNH "
                    "của thư viện — có thể sai nếu địa chỉ thật nằm ở phần "
                    "bị tách sang phường khác. Nên đối chiếu thủ công khi "
                    "trường này = true.")


class ConvertItem(BaseModel):
    input: str = Field(..., description="Chuỗi đưa vào bước chuyển đổi")
    source: Literal["addresses", "chunks_original"]
    status: Literal["converted", "already_new", "province_only", "failed"]
    old_admin_era: Era | None = Field(
        None, description="Địa chỉ đầu vào thuộc danh mục nào")
    new: NewUnit | None = None
    note: str | None = None
    # chỉ có khi lấy từ chunks_original
    chunk_index: int | None = None
    start_position: int | None = None
    end_position: int | None = None


class ConvertResponse(BaseModel):
    items: list[ConvertItem]
    meta: Meta


class ExtractConvertOptions(ExtractOptions):
    engine: Literal["rule", "hybrid"] = Field(
        "rule",
        description="'rule' = luật + danh mục (nhanh). 'hybrid' = thêm model "
                    "NER, bắt được cả địa chỉ viết không có tiền tố cấp.")
    keep_street: bool = Field(
        True, description="Giữ số nhà + tên đường trong địa chỉ mới.")
    only_converted: bool = Field(
        False,
        description="Chỉ trả về những địa chỉ chuyển đổi thành công, bỏ qua "
                    "dòng province_only / failed.")


class ExtractConvertRequest(BaseModel):
    chunks_original: list[str] = Field(
        ...,
        description="Văn bản nguồn, giữ NGUYÊN VĂN.",
        examples=[[
            "**[SOURCE]** mia : Nhà Quốc hội Việt Nam tọa lạc tại số 1 đường "
            "Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội.",
        ]],
    )
    options: ExtractConvertOptions = ExtractConvertOptions()


class ExtractConvertItem(BaseModel):
    """Một địa chỉ tìm thấy trong văn bản, kèm dạng sau sáp nhập."""

    old: Location = Field(..., description="Địa chỉ ĐÚNG NHƯ trong văn bản")
    new: NewUnit | None = Field(None, description="Dạng sau sáp nhập 1/7/2025")
    convert_status: Literal["converted", "already_new", "province_only",
                            "failed"]
    note: str | None = None


class ExtractConvertResponse(BaseModel):
    items: list[ExtractConvertItem]
    meta: Meta


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    engine: str


class Info(BaseModel):
    version: str
    engine: str
    n_provinces_legacy: int
    n_districts_legacy: int
    n_wards_legacy: int
    n_provinces_2025: int
    n_wards_2025: int
    statuses: dict[str, str]
    notes: list[str]
    hybrid_available: bool = Field(
        False, description="Image này có kèm thư viện model cho "
                           "/v1/extract/hybrid không")
    weight_dir: str | None = Field(
        None, description="Thư mục weight gắn từ ngoài (WEIGHT_DIR)")
    ner_model: str | None = Field(
        None, description="Path local hoặc HF id của model NER đang dùng")

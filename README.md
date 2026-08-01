# extract-address

Trích xuất địa chỉ hành chính Việt Nam từ các chunk văn bản hỗn hợp Việt/Anh,
trả về `{"locations": [{ward, district, province, value, ...}]}`.

Repo có hai tầng, tách bạch:

| | Ở đâu | Là gì |
|---|---|---|
| **Sản phẩm** | [`deploy/`](deploy/README.md) | Engine + API + web UI + Docker. Đây là thứ đem bàn giao. |
| **Xưởng đo** | `bench/`, `tools/`, `data/` | Bộ sinh dữ liệu và bộ đo chạy **trên chính engine trong `deploy/src`**. |

Nguyên tắc: **chỉ có một bản engine**. `bench/` và `tools/` import
`deploy.src.extractor`, không giữ bản sao riêng — trước đây repo có hai bản
`extract_address.py` / `deploy/src/extractor.py` giống hệt nhau và chúng đã bắt
đầu trôi khỏi nhau.

## Bố cục

```
deploy/                 GÓI BÀN GIAO — có README riêng, đọc file đó để chạy thật
  src/extractor.py        engine: regex tiền tố + gazetteer hành chính
  src/ner.py              nhánh hybrid: model NER đề xuất ứng viên
  src/api.py  src/ui.py   FastAPI + giao diện tự kiểm thử
  weight/                 weight GLiNER (tải riêng, không commit)

data/                   DỮ LIỆU VIẾT TAY — ground truth, không sinh lại được
  testcases.json          17 case hồi quy, có đáp án từng span
  failcases.json          18 case biên đã biết là khó, kèm lý do
  sample_input.json       input mẫu để chạy thử

tools/                  BỘ SINH DỮ LIỆU -> build/
  make_benchmark500.py    500 case phủ 63/63 tỉnh, từ danh mục nhà nước
  make_hard.py            120 case "khó": không tiền tố cấp, sai chính tả
  make_messy.py           viết lại bộ 500 theo kiểu gõ đời thật
  templates.py            khung văn bản dùng chung

bench/                  BỘ ĐO
  scoring.py              chấm điểm span dùng chung (khớp vị trí, P/R/F1)
  eval_testcases.py       cổng hồi quy trên data/testcases.json
  report500.py            chạy bộ 500, mổ lỗi theo nhóm, xuất Excel
  ab_ner.py               A/B nhánh luật vs nhánh hybrid
  failcases.py            theo dõi tiến độ trên các case biên
  scaling.py              đo thời gian theo quy mô input

build/                  SINH RA — xoá thoải mái, chạy tools/ là có lại
paths.py                đường dẫn chuẩn, tính từ gốc repo chứ không từ CWD
```

## Cài đặt

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # gồm torch + gliner cho nhánh hybrid
```

Chỉ chạy nhánh luật thì `pip install -r deploy/requirements.txt` là đủ — nhẹ hơn
~1GB vì không cần torch.

## Chạy bộ đo

Mọi script chạy bằng `python -m`, từ **gốc repo**:

```bash
# 1. sinh dữ liệu đo (deterministic — cùng seed cho cùng file)
python -m tools.make_benchmark500      # -> build/benchmark500.json
python -m tools.make_hard              # -> build/benchmark_hard.json
python -m tools.make_messy             # -> build/benchmark_messy.json

# 2. đo
python -m bench.eval_testcases                     # cổng hồi quy, thoát != 0 nếu sai
python -m bench.report500                          # bộ 500
python -m bench.report500 -f build/benchmark_messy.json
python -m bench.report500 -x build/bao_cao.xlsx    # kèm báo cáo Excel 3 sheet
python -m bench.failcases -v                       # case biên + lý do
python -m bench.ab_ner                             # A/B luật vs hybrid (cần GPU/weight)
python -m bench.scaling --sizes 1,8,64,512         # thời gian theo quy mô
```

Số đo hiện tại trên máy có RTX 5060:

| Bộ đo | Lệnh | Kết quả |
|---|---|---|
| 17 case hồi quy | `bench.eval_testcases` | 17/17, P=R=F1=1.000 |
| 500 case, 63/63 tỉnh | `bench.report500` | 500/500, F1=1.0000, ~1.4 ms/case |
| 18 case biên | `bench.failcases` | 18/18 |
| 120 case "khó" | `bench.ab_ner` | luật 30/120 trọn · hybrid **66/120** |

Bộ "khó" là chỗ hai nhánh tách nhau: với địa chỉ viết không có tiền tố cấp
(`Quảng Hưng, Quảng Trạch, Quảng Bình`) nhánh luật chỉ trọn 1/40, nhánh hybrid
trọn 37/40. Nhóm "tỉnh 1 âm tiết viết thường" (`huế`) thì cả hai đều 0/40 —
điểm yếu còn lại, ghi nhận chứ chưa xử lý.

## Chấm điểm

`bench/scoring.py` là nơi duy nhất định nghĩa "thế nào là khớp":

- Một bản ghi khớp khi trùng **đúng vị trí ký tự** `(chunk_index, start, end)`.
- Khớp vị trí rồi mới so từng trường. Lệch trường vẫn tính là true positive
  nhưng ghi riêng ở `field_errors` — bỏ sót cả một địa chỉ nghiêm trọng hơn là
  ghi sai tên phường của địa chỉ đã tìm ra.
- `bench/ab_ner.py` cố ý dùng thang **nới lỏng** riêng (đếm theo cấp
  phường/quận/tỉnh bắt được, bỏ dấu bỏ hoa thường): khi so hai engine, nhận
  đúng địa chỉ quan trọng hơn ranh giới ký tự.

## Lưu ý

- `deploy/src/extractor.py` nhận tham số `tagger`, nhưng đó là **đường chẩn
  đoán**: nó chỉ điền trường `ner` để hiển thị, không đổi `locations`. Nhánh
  hybrid thật nằm ở `deploy/src/ner.py::extract_hybrid`.
- Bộ parse chạy `ParseMode.LEGACY` trước (địa chỉ trước 1/7/2025, còn cấp
  quận/huyện), fallback `FROM_2025`. Sau sáp nhập 7/2025 cấp quận đã bỏ.
- `inferred_admin: true` là **suy luận** từ ngữ cảnh tài liệu, không phải trích
  xuất. Lọc theo cờ này nếu cần độ chính xác tuyệt đối.
- `build/` không commit. Ba bộ sinh đều deterministic nên ai chạy cũng ra file
  giống hệt nhau — không cần lưu vào repo.

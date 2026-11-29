# CLAUDE.md

Trích xuất địa chỉ hành chính Việt Nam từ chunk văn bản hỗn hợp Việt/Anh.

## Bố cục

| Tầng | Thư mục | Vai trò |
|---|---|---|
| Thư viện | `src/vnaddress/` | Engine + FastAPI + web UI. Gói cài được bằng pip. |
| Đóng gói | `deploy/` | CHỈ Dockerfile, compose, `.env.example`, scripts. |
| Xưởng đo | `bench/`, `tools/`, `data/` | Sinh dữ liệu và đo, chạy trên chính gói `vnaddress`. |

```
src/vnaddress/extractor.py    engine: regex tiền tố + gazetteer
src/vnaddress/ner.py          nhánh hybrid: model đề xuất ứng viên
src/vnaddress/web/            api.py · ui.py · main.py  (FastAPI + /ui)
pyproject.toml                khai báo phụ thuộc DUY NHẤT, có extras [ner] [dev]
data/                         ground truth viết tay — không sinh lại được
tools/                        bộ sinh dữ liệu -> build/
bench/                        bộ đo; scoring.py là nơi DUY NHẤT định nghĩa "khớp"
tests/                        pytest; smoke_test.py nghiệm thu service đang chạy
build/                        sinh ra, gitignored, xoá thoải mái
```

## Quy tắc bắt buộc

**Một đường import duy nhất.** Ở repo, trong container, trong `bench/` — đều là:

```python
from vnaddress import extractor as EA, gazetteer as GZ, ner as NER
```

Không tạo bản sao `extractor.py` / `gazetteer.py` ngoài `src/vnaddress/`. Repo
từng có hai bản giống hệt và chúng đã trôi khỏi nhau trước khi bị gộp lại.

**Bất biến quan trọng nhất** — mọi thay đổi phải giữ:

```python
chunks_original[chunk_index][start_position:end_position] == value
```

Đầu vào giữ **nguyên văn**, không làm sạch trước: mọi thao tác làm sạch đều phá
vị trí ký tự.

**Model không được tự quyết.** Span do NER đề xuất vẫn phải tra được trong danh
mục hành chính VÀ ghép được theo quan hệ phường–quận–tỉnh với đơn vị đã nhận ở
gần đó (`src/vnaddress/ner.py`). Bỏ ràng buộc này thì precision tụt 1.000 -> 0.851.

## Chạy

```bash
pip install -e ".[ner,dev]"      # nhánh luật thôi: pip install -e .

python -m bench.eval_testcases   # cổng hồi quy — phải 17/17
python -m bench.report500        # phải 500/500, F1=1.0000
python -m bench.failcases        # 18/18
python -m tools.make_benchmark500

uvicorn vnaddress.web.main:app --port 8000
```

`bench/` và `tools/` chạy bằng `python -m` từ **gốc repo** (chúng không phải gói
cài đặt). Bản thân `vnaddress` thì import được từ mọi CWD sau khi `pip install -e .`.

Môi trường ảo của máy này: `./.venv-cuda/bin/python`.

Docker: build context là **gốc repo** (compose đặt `context: ..`). Cấu hình ở
`deploy/.env` — `cp .env.example .env` trước khi `docker compose up`. File
compose chỉ nêu TÊN biến. `WEIGHT_DIR` là gốc của mọi path weight; `HF_HOME` suy
ra `= $WEIGHT_DIR/hf`.

## Cổng chất lượng

Sửa engine xong phải chạy lại và giữ nguyên các số này:

| Lệnh | Kỳ vọng |
|---|---|
| `python -m pytest` | 49 pass |
| `python -m bench.eval_testcases` | 17/17, P=R=F1=1.000 |
| `python -m bench.report500` | 500/500, F1=1.0000 |
| `python -m bench.report500 -f build/benchmark_messy.json` | 475/475, F1=1.0000 |
| `python -m bench.failcases` | 18/18 |
| `python tests/smoke_test.py <host>` | 53 pass (image slim) / 56 (có NER) |

`bench/ab_ner.py` cần GPU + weight; chỉ chạy khi đụng tới nhánh hybrid.

## Bẫy đã biết

- Đừng đưa tên đường vào `vietnamadminunits.convert_address()`: gặp xã bị tách
  nó gửi cả địa chỉ sang ArcGIS. Luôn đi qua `converter._convert_offline`.
- Đừng gán đè `EA.find_subspans`; truyền `finder=` (API chạy đa luồng).

- `extract_with_trace(tagger=...)` **không** bật nhánh hybrid — tham số đó chỉ
  điền trường chẩn đoán `ner` để hiển thị. Hybrid thật là `ner.extract_hybrid`.
- Import nội bộ trong `src/vnaddress/` là **import tương đối**. Từ `web/` phải
  lên hai chấm (`from .. import extractor`), trừ khi gọi module cùng nằm trong
  `web/` (`from .api import app`).
- Phụ thuộc khai báo **chỉ** ở `pyproject.toml`. Đừng dựng lại
  `requirements.txt` — ba file cũ đã bị gộp vào đây vì chúng trôi khỏi nhau.
- Build context là gốc repo, nên `.dockerignore` ở gốc repo mới có tác dụng.
  Thiếu nó thì `.venv-cuda/` và `deploy/weight/` (~2.5GB) bị gửi vào context.
- `build/` không commit. Ba bộ sinh đều deterministic (seed cố định) nên chạy
  lại ra file byte-identical — đừng commit chúng "cho chắc".
- Đừng xoá `.venv-cuda/` (môi trường thật của máy) hay `deploy/weight/`.

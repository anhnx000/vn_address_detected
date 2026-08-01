---
name: serving-address-api
description: Khởi động service extract-address (FastAPI + web UI) tại chỗ hoặc bằng Docker compose, rồi nghiệm thu bằng smoke test. Dùng khi user muốn chạy server, dựng container, build image slim hay ner, mở /ui hoặc /docs, gọi thử endpoint /v1/extract, hoặc gặp lỗi weight/NER không nạp được và endpoint /hybrid trả 503.
---

# Chạy service extract-address

Một cổng, một container: vừa API vừa web UI tự kiểm thử.

## Chọn cách chạy

**Đang sửa code Python?** → A. Chạy tại chỗ, khởi động ~1s.
**Cần nghiệm thu bản đóng gói?** → B. Docker.

## A. Chạy tại chỗ

Cài một lần `pip install -e ".[ner,dev]"`, rồi chạy từ bất kỳ đâu — đường import
y hệt trong container:

```bash
./.venv-cuda/bin/uvicorn vnaddress.web.main:app --host 127.0.0.1 --port 8000
```

`main.py` là **module ASGI, không phải script** — `python -m vnaddress.web.main`
chỉ import rồi thoát, không dựng server.

## B. Docker

Làm việc trong `deploy/`. **Bước 0 bắt buộc:**

```bash
cd deploy
cp .env.example .env
docker compose up -d --build
```

Thiếu `.env` thì compose thay mọi biến bằng **chuỗi rỗng** và container chạy sai.

Đổi cấu hình: sửa `.env` (lâu dài), hoặc đặt biến ngay trước lệnh (tạm thời, ghi
đè `.env`). Bản NER cần weight trước:

```bash
bash scripts/fetch_weights.sh
VARIANT=ner WORKERS=1 MEMORY_LIMIT=6g START_PERIOD=90s docker compose up -d --build
```

## Nghiệm thu

Chờ healthy rồi chạy smoke test:

```bash
curl -s localhost:8000/health
python tests/smoke_test.py http://127.0.0.1:8000
```

| Chạy kiểu gì | Kỳ vọng |
|---|---|
| image **slim** | 53 pass, 0 fail — bộ test tự khẳng định `/hybrid` trả 503 |
| image **ner**, hoặc tại chỗ có weight | 56 pass, 0 fail |

Bộ test rẽ nhánh theo `hybrid_available` trong `/v1/info`, nên số lượng khác
nhau là bình thường. Điều kiện là **0 fail**.

Giao diện: http://127.0.0.1:8000/ui · OpenAPI: `/docs`

## Khi có lỗi

`/hybrid` trả 503, hoặc log báo không nạp được model → xem
[reference/weight-troubleshooting.md](reference/weight-troubleshooting.md).

## Ràng buộc

- Mọi path weight neo vào **một** biến gốc `WEIGHT_DIR`. `HF_HOME` suy ra
  `= $WEIGHT_DIR/hf`, đừng khai báo lại rời rạc trong compose.
- Build context là **gốc repo** (`context: ..` trong compose), vì `src/` và
  `pyproject.toml` nằm ngoài `deploy/`.
- Thêm biến môi trường vào compose xong phải chạy `docker compose config` để
  xác nhận — YAML **không cảnh báo khoá trùng**, nó lặng lẽ lấy giá trị cuối.
- `gpus: all` là vô điều kiện: host không GPU thì bản slim cũng không `up` được.
  Đặt `TORCH_CUDA=cpu` trong `.env` và xoá dòng `gpus`.
- Dừng server nền: `pgrep -f uvicorn | xargs -r kill`. **Đừng**
  `pkill -f "uvicorn vnaddress.web.main"` trong cùng lệnh bash — pattern khớp luôn
  shell đang chạy lệnh đó và giết chính nó.

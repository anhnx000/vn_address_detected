---
name: benchmarking-extraction
description: Chạy và đọc bộ đo chất lượng của repo extract-address (eval_testcases, report500, failcases, ab_ner, scaling), sinh lại dữ liệu đo trong build/, và chẩn đoán khi điểm tụt. Dùng khi user muốn đo, benchmark, chạy hồi quy, hỏi "có tụt điểm không", hoặc ngay sau khi sửa src/vnaddress/extractor.py, gazetteer.py hay ner.py.
---

# Đo chất lượng extract-address

Chạy mọi lệnh từ **gốc repo** bằng `python -m`. Trên máy này dùng
`./.venv-cuda/bin/python`. Chưa cài thì `pip install -e ".[ner,dev]"`.

## Checklist

Chép checklist này vào câu trả lời và tick dần:

```
- [ ] 1. Có dữ liệu đo trong build/
- [ ] 2. Chạy cổng nhanh (eval_testcases, failcases)
- [ ] 3. Chạy bộ 500 (report500)
- [ ] 4. Đối chiếu bảng kỳ vọng
- [ ] 5. Nếu đỏ: chẩn đoán rồi sửa, quay lại bước 2
```

## Bước 1 — dữ liệu đo

`build/` không commit. Thiếu thì script báo lỗi kèm hướng dẫn. Sinh lại:

```bash
python -m tools.make_benchmark500      # -> build/benchmark500.json
python -m tools.make_hard              # -> build/benchmark_hard.json
python -m tools.make_messy             # cần benchmark500.json trước
```

Cả ba deterministic (seed cố định) — chạy lại ra file byte-identical.

## Bước 2–3 — chạy, nhanh trước chậm sau

```bash
python -m bench.eval_testcases     # ~2s  cổng hồi quy chính
python -m bench.failcases          # ~2s  case biên
python -m bench.report500          # ~1s  bộ 500
python -m bench.report500 -f build/benchmark_messy.json
```

Chỉ khi đụng nhánh hybrid (`src/vnaddress/ner.py`) — cần GPU + weight, vài phút:

```bash
python -m bench.ab_ner
```

## Bước 4 — bảng kỳ vọng

| Lệnh | Phải đạt |
|---|---|
| `bench.eval_testcases` | 17/17, P=R=F1=1.000 |
| `bench.report500` | 500/500, F1=1.0000, ~1.4 ms/case |
| `bench.report500 -f ...messy.json` | 475/475, F1=1.0000 |
| `bench.failcases` | 18/18 |
| `bench.ab_ner` | luật 30/120 trọn · hybrid 66/120 trọn |

`eval_testcases` và `report500` thoát `!= 0` khi có case sai — dùng làm cổng CI.
`failcases` **luôn** thoát 0: bảng theo dõi tiến độ, không phải cổng hồi quy.

## Bước 5 — vòng lặp sửa

Lặp cho tới khi xanh, không bỏ qua bước xác nhận:

1. Đọc phân tích lỗi `report500` tự in ra (cắt theo loại lỗi, thời kỳ hành
   chính, cấp huyện/xã, kiểu gõ, tỉnh) **trước khi** mở code.
2. Sửa.
3. Chạy lại từ bước 2. Chỉ dừng khi mọi con số khớp bảng trên.

Chẩn đoán sâu — cách đọc từng loại lỗi, ngữ nghĩa chấm điểm, các bẫy đã gặp:
xem [reference/interpreting-failures.md](reference/interpreting-failures.md).

## Ràng buộc

- Quy tắc chấm nằm ở `bench/scoring.py` — nơi **duy nhất**. Sửa cách chấm thì
  sửa ở đó, đừng cài lại phép so khớp trong từng script.
- `bench/` phải `from vnaddress import extractor as EA`. Script đo nào tự cài
  lại logic trích xuất là lỗi — bộ đo phải đo đúng hàng thật.
- Điểm tụt sau khi sửa engine: kiểm tra bất biến
  `chunks_original[chunk_index][start:end] == value` trước tiên.

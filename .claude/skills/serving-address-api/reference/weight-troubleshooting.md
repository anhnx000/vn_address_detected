# Gỡ lỗi weight và nhánh NER

## Mục lục

- Chẩn đoán một lệnh
- Đọc kết quả describe()
- Bốn nguyên nhân thường gặp
- Thứ tự resolve trong weights.py
- Kiểm tra cấu hình compose

## Chẩn đoán một lệnh

Xem đường dẫn **thật** mà code resolve ra, đừng đoán theo file cấu hình:

```bash
# tại chỗ
python -c "from vnaddress import weights as W; print(W.describe())"

# trong container — CÙNG đường import
docker exec vn-address python -c "from vnaddress import weights as W; print(W.describe())"
```

## Đọc kết quả describe()

Đúng thì phải thấy:

```
weight_dir       = /srv/weight
hf_home          = /srv/weight/hf
ner_model        = /srv/weight/gliner_multi-v2.1
ner_model_local  = True
```

Dấu hiệu hỏng:

| Triệu chứng | Nghĩa |
|---|---|
| `ner_model = urchade/gliner_multi-v2.1` | **không thấy weight local**, đang định tải từ HF hub. Với `HF_HUB_OFFLINE=1` sẽ hỏng. |
| `ner_model_local = False` | như trên |
| `hf_home` lồng hai lần (`.../hf/hf`) | `WEIGHT_DIR` đang trỏ vào chính thư mục `hf` |
| `weight_dir` kết thúc bằng `/hf` | `WEIGHT_DIR` bị đặt sai |

## Bốn nguyên nhân thường gặp

**1. Khoá trùng trong compose.** YAML lấy giá trị **cuối** và không cảnh báo.
Từng có ba khoá `WEIGHT_DIR` liền nhau trong `environment:`, làm container nhận
`WEIGHT_DIR=/srv/weight/hf` còn `NER_MODEL` và `HF_HOME` không hề được đặt. Kiểm:

```bash
cd deploy && docker compose config | grep -A15 environment
```

**2. Thiếu `.env`.** Compose thay biến bằng chuỗi rỗng → `WEIGHT_DIR=""`. Sửa:
`cp .env.example .env`.

**3. Tên thư mục model không khớp `NER_MODEL`.** Weight phải nằm đúng ở
`$WEIGHT_DIR/$NER_MODEL`. Kiểm tra bên trong container:

```bash
docker exec vn-address ls -la /srv/weight
```

**4. Image slim.** Bản slim **cố ý** không có torch/gliner, trả 503 trên mọi path
`/hybrid`. Đó là hành vi đúng, không phải lỗi. Cần hybrid thì build `VARIANT=ner`.
Xác nhận bằng `curl -s localhost:8000/v1/info | grep hybrid_available`.

## Thứ tự resolve trong weights.py

`resolve_ner_model()` thử lần lượt:

1. `NER_MODEL_DIR` — path tuyệt đối, ghi đè tất cả. Không tồn tại thì raise
   `FileNotFoundError` kèm hướng dẫn.
2. `NER_MODEL` nếu bản thân nó là thư mục có thật trên đĩa.
3. `$WEIGHT_DIR/$NER_MODEL` ← **đường bình thường**.
4. `$WEIGHT_DIR/gliner_multi-v2.1` (alias mặc định).
5. HF hub id `urchade/gliner_multi-v2.1` ← chạm tới đây là đã thất bại khi offline.

`weight_dir()` lấy `WEIGHT_DIR`; không có thì `/srv/weight` nếu tồn tại (trong
container), không nữa thì `deploy/weight` (chạy local). Nhờ nhánh cuối, chạy tại
chỗ từ gốc repo là tìm thấy weight ngay, không cần đặt biến gì.

`ensure_hf_home()` đặt `HF_HOME = $WEIGHT_DIR/hf` nếu chưa có, và **mkdir**.
Nếu `WEIGHT_DIR` trỏ vào mount `:ro` mà thư mục chưa tồn tại, mkdir sẽ raise.

## Vì sao HF_HOME vẫn nằm trong Dockerfile

`HF_HOME` được các thư viện HuggingFace đọc **lúc import**, trước khi
`ensure_hf_home()` kịp chạy. Vì vậy nó phải là ENV thật trong image, không thể
chỉ dựa vào việc suy ra trong Python. Đừng "dọn" bằng cách xoá nó khỏi
Dockerfile — chỉ bỏ khỏi `docker-compose.yaml` là đủ, vì mount luôn cố định vào
`/srv/weight`.

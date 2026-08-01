# weight/ — mount vào container tại WEIGHT_DIR (/srv/weight)

Toàn bộ weight model nằm **ngoài image**, gắn vào lúc chạy:

```
weight/
  gliner_multi-v2.1/     # weight GLiNER (local_dir)
  hf/                    # HF_HOME: tokenizer microsoft/mdeberta-v3-base
  README.md
```

## Tải / copy weight

**Ưu tiên copy từ cache local** (không tốn mạng):

```bash
cd deploy
bash scripts/fetch_weights.sh
# cache ở chỗ khác:
HF_CACHE=/path/to/.cache/huggingface bash scripts/fetch_weights.sh
```

Script `rsync` từ `~/.cache/huggingface/hub/…` vào `weight/`. Chỉ khi máy
chưa từng tải model mới cần `huggingface-cli download` một lần.

## Code load từ đâu

`src/weights.py` resolve path theo thứ tự:

| Biến | Ý nghĩa |
|---|---|
| `WEIGHT_DIR` | Thư mục weight gắn từ host (mặc định `/srv/weight`) |
| `NER_MODEL_DIR` | Path tuyệt đối tới folder model — ghi đè tất cả |
| `NER_MODEL` | Tên thư mục con dưới `WEIGHT_DIR` (mặc định `gliner_multi-v2.1`) |
| `HF_HOME` | Cache tokenizer; compose đặt = `$WEIGHT_DIR/hf` |

`GET /v1/info` trả về `weight_dir` + `ner_model` đang dùng.

## Gazetteer hành chính (~11 MB)

Không nằm ở đây — đi kèm gói `vietnamadminunits` trong image qua pip:

| Tệp | Nội dung |
|---|---|
| `dataset.db` | danh mục cũ + mới |
| `parser_*.json` | từ điển tra cứu |
| `converter_2025.json` | ánh xạ cũ → mới |

## Chạy NER

```bash
# tải weight trước (một lần)
bash scripts/fetch_weights.sh

VARIANT=ner WORKERS=1 MEMORY_LIMIT=4g START_PERIOD=90s \
  docker compose up -d --build

# gắn weight từ path khác trên host:
WEIGHT_HOST=/data/vn-address-weight VARIANT=ner WORKERS=1 MEMORY_LIMIT=4g \
  docker compose up -d
```

Image `slim` không cài torch/gliner — path `/hybrid` trả `503`. Bản `ner`
cần ≥ 4 GB RAM.

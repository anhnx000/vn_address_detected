# Vietnam Address Extraction — gói triển khai

Trích xuất địa chỉ hành chính Việt Nam từ văn bản hỗn hợp Việt/Anh. Đóng gói
sẵn để build image và bàn giao cho bên khác deploy: **một cổng, một container**,
vừa có API vừa có web UI tự kiểm thử.

```
POST /v1/extract                    trích xuất bằng luật + danh mục (nhanh)
POST /v1/extract/hybrid             trích xuất + model NER (recall cao hơn)
POST /v1/convert                    ánh xạ địa chỉ CŨ -> sau sáp nhập 1/7/2025
POST /v1/convert/hybrid             như trên; trích từ văn bản bằng NER
POST /v1/extract_and_convert        trích xuất + chuyển đổi, 1 lượt (luật)
POST /v1/extract_and_convert/hybrid như trên + model NER
POST /v1/extract.xlsx               trả file Excel (luật)
POST /v1/extract/hybrid.xlsx        trả file Excel + model NER
GET  /health                        kiểm tra sống (dùng cho k8s liveness/readiness)
GET  /v1/info                       quy mô danh mục + ý nghĩa status + có model hay không
GET  /docs                          OpenAPI / Swagger UI
GET  /ui                            giao diện tự kiểm thử (chọn được engine)
```

Mỗi endpoint có **hai bản**: không `/hybrid` (luật, nhanh) và `/hybrid` (thêm
NER, bắt được địa chỉ viết không tiền tố cấp). Image `slim` trả `503` trên mọi
path `/hybrid`; image `ner` (`VARIANT=ner`) mới chạy được.

## Chọn endpoint nào

| | `/v1/extract` | `/v1/extract/hybrid` |
|---|---|---|
| Engine | luật tiền tố + danh mục | thêm model NER đề xuất ứng viên |
| Địa chỉ có tiền tố cấp | 100% trên mọi bộ đo | như trái |
| Địa chỉ **không** tiền tố (`Quảng Hưng, Quảng Trạch, Quảng Bình`) | 1/40 trọn | **37/40 trọn** |
| Tên gõ sai chính tả | 29/40 trọn | 29/40 trọn |
| Tổng bộ 120 tài liệu khó | 30/120 trọn | **66/120 trọn** |
| False positive | 0 | 0 |
| Tốc độ | ~1 ms/tài liệu | **32 ms/tài liệu (GPU)** · ~800 ms (CPU) |
| Cần GPU | không | nên có |

Model **không được tự quyết**: span nó đề xuất vẫn phải tra được trong danh mục
hành chính, và phải ghép được theo quan hệ phường–quận–tỉnh với một đơn vị đã
nhận ở gần đó. Nhờ ràng buộc này precision giữ nguyên 1.000 (bỏ ràng buộc thì
tụt xuống 0.851).

## Chạy nhanh — copy & paste

Làm việc trong thư mục `deploy/`:

```bash
cd /home/<user>/work/extract-address/deploy
```

**Bước 0 cho mọi biến thể** — tạo `.env`. File `docker-compose.yaml` chỉ nêu
TÊN biến, mọi giá trị nằm ở `.env`; thiếu file này thì compose thay biến bằng
chuỗi rỗng và container chạy sai:

```bash
cp .env.example .env
```

Mọi tuỳ chọn (biến thể, cổng, số worker, path weight, giới hạn RAM) đều có
trong `.env.example` kèm giải thích. Sửa file `.env` là cách chỉnh **lâu dài**;
đặt biến ngay trước lệnh `docker compose` là cách chỉnh **tạm thời** cho một
lần chạy, và nó ghi đè `.env`.

### A. Bản luật (slim) — không cần weight NER

```bash
cd /home/<user>/work/extract-address/deploy
cp .env.example .env            # mặc định đã là VARIANT=slim

docker compose down 2>/dev/null || true
docker compose up -d --build

# chờ healthy rồi kiểm tra
sleep 3
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/v1/info | python3 -m json.tool | head -30

# smoke test + ví dụ curl
python3 tests/smoke_test.py http://127.0.0.1:8000
HOST=http://127.0.0.1:8000 bash examples/curl.sh
```

UI: http://localhost:8000/ui · Docs: http://localhost:8000/docs

---

### B. Bản NER (luật + hybrid) — cần weight trong `./weight`

```bash
cd /home/<user>/work/extract-address/deploy

# 1) Copy weight từ cache HuggingFace LOCAL (không tải lại mạng)
#    Cần sẵn: ~/.cache/huggingface/hub/models--urchade--gliner_multi-v2.1
#              ~/.cache/huggingface/hub/models--microsoft--mdeberta-v3-base
bash scripts/fetch_weights.sh

# 2) Build + chạy image ner (>= 4 GB RAM)
docker compose down 2>/dev/null || true
VARIANT=ner WORKERS=1 MEMORY_LIMIT=4g START_PERIOD=90s \
  docker compose up -d --build

# 3) Kiểm tra
sleep 5
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/v1/info | python3 -c "
import json,sys
d=json.load(sys.stdin)
print('hybrid_available =', d['hybrid_available'])
print('weight_dir       =', d.get('weight_dir'))
print('ner_model        =', d.get('ner_model'))
"

# 4) Thử hybrid (địa chỉ không tiền tố cấp)
curl -s -X POST http://127.0.0.1:8000/v1/extract/hybrid \
  -H 'Content-Type: application/json' \
  -d '{"chunks_original":["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, Quảng Hưng, Quảng Trạch, Quảng Bình."]}' \
  | python3 -m json.tool

# 5) Smoke test đầy đủ
python3 tests/smoke_test.py http://127.0.0.1:8000
```

Gắn weight từ thư mục khác trên host:

```bash
cd /home/<user>/work/extract-address/deploy
WEIGHT_HOST=/data/vn-address-weight \
VARIANT=ner WORKERS=1 MEMORY_LIMIT=4g START_PERIOD=90s \
  docker compose up -d --build
```

---

### B2. NER trên GPU — **không tải CUDA** (dùng `.venv-cuda` sẵn có)

```bash
cd /home/<user>/work/extract-address/deploy
docker compose down 2>/dev/null || true
bash scripts/run_gpu.sh
# mở http://127.0.0.1:8000/ui/
```

---

### C. Lệnh hay dùng

```bash
cd /home/<user>/work/extract-address/deploy

docker compose ps
docker compose logs -f --tail=100
docker compose down

# xem path weight đang dùng trong container
curl -s http://127.0.0.1:8000/v1/info | python3 -c "
import json,sys; d=json.load(sys.stdin)
print(d.get('weight_dir'), '->', d.get('ner_model'))
"
```

## Build tay (không dùng compose)

```bash
cd /home/<user>/work/extract-address/deploy

# slim — chạy ở GỐC REPO vì context gồm src/ và pyproject.toml
cd /home/<user>/work/extract-address
docker build -f deploy/Dockerfile -t vn-address:1.5.0-slim .
docker run --rm -d --name vn-address -p 8000:8000 \
  -v "$PWD/weight:/srv/weight:ro" \
  vn-address:1.5.0-slim

# ner
bash scripts/fetch_weights.sh
docker build -f deploy/Dockerfile -t vn-address:1.5.0-ner --build-arg VARIANT=ner .
docker run --rm -d --name vn-address -p 8000:8000 --memory=4g \
  -v "$PWD/weight:/srv/weight:ro" \
  -e WORKERS=1 \
  vn-address:1.5.0-ner
```

`WEIGHT_DIR=/srv/weight`, `HF_HOME=$WEIGHT_DIR/hf` và `HF_HUB_OFFLINE=1` đã là
ENV sẵn trong image — chỉ truyền `-e` khi muốn ĐỔI. Dùng weight khác thì đổi
đúng một biến, là tên thư mục con:

```bash
docker run ... -e NER_MODEL=gliner_multi-v2.5 vn-address:1.5.0-ner
```

## Hợp đồng dữ liệu

Đầu vào giữ **nguyên văn**, không làm sạch trước — mọi thao tác làm sạch đều
phá vị trí ký tự.

```jsonc
{
  "chunks_original": [
    "**[SOURCE]** news : The National Assembly Building at 1 Doc Lap Street will open this week.",
    "**[SOURCE]** mia : Nhà Quốc hội Việt Nam tọa lạc tại số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội."
  ],
  "options": { "infer_context": false, "slim": true }
}
```

Đầu ra:

```jsonc
{
  "locations": [{
    "ward": "phường Điện Biên",
    "value": "phường Điện Biên, quận Ba Đình, Hà Nội",
    "status": "ok",
    "district": "quận Ba Đình",
    "province": "Hà Nội",
    "chunk_index": 1,
    "start_position": 73,
    "end_position": 111
  }],
  "meta": { "n_chunks": 2, "n_chars": 210, "n_locations": 1,
            "elapsed_ms": 1.314, "engine": "regex + gazetteer (vietnamadminunits)" }
}
```

**Bất biến quan trọng nhất:**

```python
chunks_original[chunk_index][start_position:end_position] == value   # luôn đúng
```

Nhờ vậy bên tiêu thụ luôn truy ngược được về đúng đoạn văn bản gốc. Giao diện
`/ui` có bảng *Tự kiểm tra* xác nhận bất biến này ngay trên màn hình.

`ward` / `district` / `province` giữ **nguyên văn cách viết trong nguồn**
(`TP.HCM`, `tỉnh Quảng Nam`, `Quận 1`). Muốn dạng chuẩn hoá + mã hành chính +
toạ độ thì đặt `options.slim = false`, sẽ có thêm `ward_norm`, `district_norm`,
`province_norm`, `*_code`, `latitude`, `longitude`, `admin_era`.

### status

| status | nghĩa | dùng được ngay? |
|---|---|---|
| `ok` | có phường/xã và tra được trong danh mục | có |
| `partial` | chỉ tới cấp tỉnh/huyện, thiếu cấp dưới | tuỳ nghiệp vụ |
| `ambiguous` | có phường nhưng không đủ thông tin định vị (`phường 1` có ở rất nhiều tỉnh) | không |
| `not_found` | ghi đủ cấp nhưng danh mục không có đơn vị này | không, cần kiểm tra nguồn |
| `inferred` | suy ra từ ngữ cảnh tài liệu, **không** có trong câu gốc | không, cần người duyệt |

## Chuyển địa chỉ cũ sang đơn vị sau sáp nhập — `POST /v1/convert`

Nhận `addresses` (chuỗi có sẵn) và/hoặc `chunks_original` (văn bản thô — hệ tự
trích xuất rồi chuyển).

```bash
curl -X POST http://localhost:8000/v1/convert -H 'Content-Type: application/json' -d '{
  "addresses": [
    "số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội",
    "59 nguyễn sỹ sách, p15, tan binh, hcm"
  ]}'
```

```jsonc
{"items": [{
  "input": "số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội",
  "source": "addresses",
  "status": "converted",
  "old_admin_era": "legacy",
  "new": {
    "ward": "Phường Ba Đình",            // 3 cấp -> 2 cấp, không còn quận
    "province": "Thành phố Hà Nội",
    "ward_code": "00004", "province_code": "01",
    "latitude": 21.03, "longitude": 105.83,
    "street": "Số 1 Đường Độc Lập",
    "full_address": "Số 1 Đường Độc Lập, Phường Ba Đình, Thành phố Hà Nội"
  }}]}
```

| `status` | nghĩa | dùng được? |
|---|---|---|
| `converted` | đổi thành công từ đơn vị cũ sang mới | có |
| `already_new` | đầu vào vốn đã theo đơn vị mới; đây là bản chuẩn hoá | có |
| `province_only` | chỉ ra được cấp tỉnh, thiếu/không tra được phường-xã | cần xem lại |
| `failed` | không tra được trong bảng ánh xạ | không |

Đo trên **2.016 địa chỉ thật lấy từ danh mục nhà nước, phủ 63/63 tỉnh**:
**2016/2016 (100%)** ra được `status = converted`/`already_new` (tức có cả
ward lẫn province khác null) ở **0,81 ms/địa chỉ** (~1.240 địa chỉ/giây). Lưu ý
con số này đo "có chuyển được không", không đo "phường mới có đúng là phường
thật của địa chỉ đó không" — xem mục *Đơn vị bị tách* ngay dưới để biết giới
hạn thật của độ chính xác.

Bảng ánh xạ lấy từ [`vietnamadminunits`](https://github.com/tranngocminhhieu/vietnamadminunits)
(`data/converter_2025.json`). Một chi tiết phải xử lý riêng: hàm
`convert_address()` của thư viện **không báo lỗi** khi tra không ra — nó trả về
`ward = None`, nên service tự phân loại `status` để bên gọi phân biệt được
"chuyển xong" với "tra không ra". Và địa chỉ vốn đã theo đơn vị mới thì không
đưa qua bảng ánh xạ (bảng chỉ có chiều cũ → mới), nếu không sẽ bị báo nhầm là
thất bại.

### Đơn vị bị tách khi sáp nhập — `new.ward_ambiguous`

Việc sáp nhập không chỉ *gộp* xã cũ lại — có **471/10.040 xã cũ (~4,7%)** bị
**tách** ra thành 2+ xã/phường mới theo ranh giới đường/số nhà. Ví dụ có thật:

```
Phường Điện Biên (Quận Ba Đình, Hà Nội — trước sáp nhập)
  -> tách thành 4 phường mới: Ba Đình, Hoàn Kiếm, Ô Chợ Dừa, Văn Miếu - Quốc Tử Giám
```

Với các đơn vị này, service **luôn trả về phương án mặc định**
(`isDefaultNewWard=True` trong bảng ánh xạ). Thư viện gốc có thể chọn theo tên
đường, nhưng bằng cách gửi cả địa chỉ sang dịch vụ geocoding ArcGIS; service cố
ý không làm vậy để chạy offline và không lộ địa chỉ ra ngoài. Nên với 4,7% đơn vị này, kết
quả trả về **có thể sai** nếu địa chỉ thật nằm ở phần bị tách sang phường khác.

Service tự phát hiện và gắn cờ trường hợp này: `new.ward_ambiguous = true`,
kèm ghi chú trong `note`. Bên tiêu thụ nên coi `ward_ambiguous = true` là "cần
đối chiếu thủ công", không phải "chắc chắn đúng" — đặc biệt với dữ liệu
logistics/giao hàng nơi sai một phường có thể làm thất lạc đơn.

### Địa chỉ trước và sau sáp nhập 1/7/2025

Việt Nam bỏ cấp quận/huyện từ 1/7/2025 (63 tỉnh → 34 tỉnh). Một tài liệu thật
hay chứa cả hai loại, nên hệ tra **cả hai danh mục** rồi chọn danh mục tra được
tới cấp xã, và ghi kết quả vào `admin_era`:

| đầu vào | `district` | `admin_era` |
|---|---|---|
| `phường Điện Biên, quận Ba Đình, Hà Nội` | `quận Ba Đình` | `legacy` |
| `xã Tam Hợp, Tỉnh Nghệ An` | `null` | `from_2025` |

`district = null` ở địa chỉ sau sáp nhập là **đúng**, không phải thiếu dữ liệu.

## Trích xuất + chuyển đổi trong 1 lượt — `POST /v1/extract_and_convert`

Gộp `/v1/extract` rồi `/v1/convert` thành một request. Có hai path:

| path | engine trích xuất |
|---|---|
| `/v1/extract_and_convert` | luật + danh mục (nhanh) |
| `/v1/extract_and_convert/hybrid` | thêm model NER |

(`options.engine = "hybrid"` trên path luật vẫn được chấp nhận để tương thích
ngược, nhưng nên gọi thẳng path `/hybrid`.)

```bash
curl -X POST http://localhost:8000/v1/extract_and_convert -H 'Content-Type: application/json' -d '{
  "chunks_original": [
    "**[SOURCE]** mia : Nhà Quốc hội tọa lạc tại số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội.",
    "**[SOURCE]** news : Bản tin không có địa chỉ nào cả."
  ]}'
```

```jsonc
{"items": [{
  "old": {                                    // ĐÚNG NHƯ trích ra từ văn bản
    "ward": "phường Điện Biên", "value": "phường Điện Biên, quận Ba Đình, Hà Nội",
    "status": "ok", "district": "quận Ba Đình", "province": "Hà Nội",
    "chunk_index": 0, "start_position": 64, "end_position": 102
  },
  "new": {                                     // dạng sau sáp nhập 1/7/2025
    "ward": "Phường Ba Đình", "province": "Thành phố Hà Nội",
    "ward_code": "00004", "province_code": "01",
    "full_address": "Phường Ba Đình, Thành phố Hà Nội",
    "ward_ambiguous": true
  },
  "convert_status": "converted",
  "note": "Đơn vị cũ này đã bị TÁCH thành nhiều phường/xã mới..."
}]}
// chunk thứ hai (không có địa chỉ) không sinh ra item nào — không phải lỗi
```

`options` (mở rộng từ `/v1/extract`):

| trường | mặc định | ý nghĩa |
|---|---|---|
| `engine` | `"rule"` | tương thích ngược; nên dùng path `/hybrid` thay vì set field này |
| `keep_street` | `true` | giữ số nhà + tên đường trong `new.full_address` |
| `only_converted` | `false` | `true` để bỏ các dòng `province_only`/`failed`, chỉ giữ dòng ghi thẳng được vào hệ đích |
| `infer_context`, `slim` | như `/v1/extract` | áp dụng cho phần trích xuất (`old`) |

`meta.n_locations` đếm số dòng `converted`/`already_new`; `meta.engine` phản
ánh engine trích xuất đã dùng (`rule`/`hybrid`), còn bước chuyển đổi luôn chạy
bằng bảng ánh xạ (không có lựa chọn engine riêng cho bước này).

## Cấu hình

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `PORT` | `8000` | cổng lắng nghe |
| `WORKERS` | `2` | số worker uvicorn; engine không giữ trạng thái nên tăng theo số CPU |
| `ENABLE_UI` | `1` | đặt `0` để tắt `/ui`, chỉ mở API ra ngoài |

Giới hạn mỗi lần gọi: 5.000 đoạn hoặc 20 triệu ký tự (trả `413` nếu vượt).

## Yêu cầu tài nguyên

Engine thuần regex + tra bảng, **không dùng mạng neural, không cần GPU**.

| | |
|---|---|
| RAM | ~330 MB (2 worker) |
| Khởi động | ~1,5 giây (nạp danh mục ~11 MB + dựng chỉ mục 13.361 đơn vị) |
| Thông lượng | ~400.000 ký tự/giây/worker (đo trên 269 KB văn bản) |
| Độ trễ | ~1,3 ms cho tài liệu 4 đoạn |

## Model weight

Gazetteer hành chính (~11 MB) đi kèm gói `vietnamadminunits==1.0.4` trong image:
10.040 phường/xã + 681 quận/huyện + 63 tỉnh (trước 7/2025) và 3.321 phường/xã +
34 tỉnh (sau sáp nhập).

Weight NER (GLiNER ~2.2 GB) **không nhúng vào image** — nằm ở `deploy/weight/`,
mount lúc chạy (`WEIGHT_DIR=/srv/weight`). Code resolve path qua `src/weights.py`:

Mọi path neo vào **một** biến gốc là `WEIGHT_DIR`; phần còn lại suy ra, nên
lúc chạy chỉ cần đổi tên thư mục model:

```
$WEIGHT_DIR/                      <- WEIGHT_DIR, chỗ mount (mặc định /srv/weight)
  $NER_MODEL/                     <- chỉ biến này thường phải đổi
  hf/                             <- HF_HOME, suy ra = $WEIGHT_DIR/hf
```

| Biến | Ý nghĩa | Mặc định |
|---|---|---|
| `WEIGHT_DIR` | Thư mục weight gắn từ host — gốc của mọi path | `/srv/weight` |
| `NER_MODEL` | **Tên thư mục con** chứa model dưới `WEIGHT_DIR` | `gliner_multi-v2.1` |
| `HF_HOME` | Cache tokenizer, suy ra từ `WEIGHT_DIR` | `$WEIGHT_DIR/hf` |
| `NER_MODEL_DIR` | Path tuyệt đối — lối thoát khi model nằm ngoài `WEIGHT_DIR` | (không đặt) |

Copy từ cache máy local (không tải lại mạng): `bash scripts/fetch_weights.sh`.
Gắn path khác: `WEIGHT_HOST=/data/vn-address-weight docker compose up -d`.
Chi tiết xem `weight/README.md`.

## Cách nhận diện — vì sao chịu được văn bản gõ ẩu

Danh mục hành chính đóng vai trò **bộ lọc**, không phải luật viết hoa. Hệ khớp
lỏng (bỏ dấu, bỏ phân biệt hoa thường, chấp nhận viết tắt) rồi **tra danh mục
để xác nhận**: `quan trọng nhất` → `trọng` không phải tên quận nào nên bị loại;
`quan Ba Dinh` → `badinh` có trong danh mục nên được nhận.

Các kiểu gõ đã kiểm chứng đều nhận đúng đủ ba cấp:

| Kiểu gõ | Ví dụ |
|---|---|
| Chuẩn | `phường Điện Biên, quận Ba Đình, Hà Nội` |
| Không dấu | `phuong Dien Bien, quan Ba Dinh, Ha Noi` |
| Viết thường toàn bộ | `phường điện biên, quận ba đình, hà nội` |
| VIẾT HOA TOÀN BỘ | `BACH DANG WARD, CAO BANG` |
| Viết tắt | `P. 3, TX. Ngã Năm, Sóc Trăng` |
| Ngoặc chú thích chen giữa | `phường Điện Biên (cũ), quận Ba Đình, Hà Nội` |
| Hậu tố tiếng Anh, mọi kiểu hoa thường | `phuoc the ward, tuy phong district, binh thuan` |
| Thứ tự đảo ngược | `Hà Nội, quận Ba Đình, phường Điện Biên` |
| Vắt qua dấu xuống dòng, thừa khoảng trắng OCR, ô bảng markdown | |
| Tên ghép có gạch nối | `Bà Rịa - Vũng Tàu`, `Phan Rang - Tháp Chàm` |
| Đặc khu (cấp xã mới 2025) | `Đặc khu Lý Sơn, Quảng Ngãi` |

### Kết quả đo

| Bộ dữ liệu | Case | Precision | Recall | F1 |
|---|---|---|---|---|
| 17 testcase đáp án người soạn | 17/17 | 1.0000 | 1.0000 | 1.0000 |
| 500 case sinh từ danh mục nhà nước, 63/63 tỉnh | 500/500 | 1.0000 | 1.0000 | 1.0000 |
| 475 case **gõ ẩu** (7 kiểu ở trên) | 475/475 | 1.0000 | 1.0000 | 1.0000 |
| 18 case biên có chủ đích | 18/18 | — | — | — |

### Sai chính tả

Tên đơn vị gõ sai vẫn nhận được nhờ khớp mờ (khoảng cách sửa đổi ≤ 1), nhưng
**chỉ khi ghép được** theo quan hệ phường–quận–tỉnh với một đơn vị đã nhận ở
gần: `phường điện biêng, quận ba đình, hà nội` → `Phường Điện Biên`. Không có
ràng buộc này thì khớp mờ quá lỏng — `Ba Đìnhh` cho ra 26 ứng viên cách nhau
đúng một ký tự.

Khi danh mục **không** khớp được tên cấp xã, `status` là `not_found` và
`ward_norm` để `null` thay vì trả một tên gần giống. Thư viện bên dưới khớp khá
lỏng (`quận Phú Tân` từng ra `Huyện An Phú`); chuẩn hoá sai âm thầm là kiểu hỏng
tệ nhất cho hệ thống tiêu thụ nên service tự kiểm chứng tên trả về có đúng là
tên ghi trong văn bản không.

### Còn hạn chế

- Tên tỉnh **một âm tiết viết thường** (`huế`) chỉ nhận khi đứng ngay sau một
  cấp hành chính khác. Ngoài ngữ cảnh đó không nhận, vì `hoa huệ` cũng bỏ dấu
  thành `hue`.
- Đơn vị **không có trong danh mục** (sai chính tả, tên đã đổi mà danh mục chưa
  cập nhật) chỉ nhận được khi viết hoa đúng chuẩn, và mang `status = not_found`.
- Địa chỉ chỉ có số nhà + tên đường, không kèm phường/quận/tỉnh, thì không được
  trích xuất — trừ khi bật `options.infer_context`, và khi đó kết quả mang
  `status = inferred` vì là **suy luận**, có thể sai.

## Cấu trúc thư mục

Thư mục này CHỈ chứa phần đóng gói. Mã nguồn nằm ở `src/vnaddress/` tại gốc repo,
và build context là gốc repo (`context: ..` trong compose).

```
deploy/
├── Dockerfile              build image (ARG VARIANT=slim|ner)
├── docker-compose.yaml     chạy nhanh 1 lệnh; giá trị lấy từ .env
├── .env.example            mọi tuỳ chọn, kèm giải thích
├── weight/                 MOUNT vào /srv/weight lúc chạy, không nhúng vào image
├── scripts/vendor_wheels.sh  tải sẵn wheel để build offline
└── examples/               request mẫu + script curl

<gốc repo>
├── pyproject.toml          phụ thuộc DUY NHẤT, extras [ner] [dev]
├── src/vnaddress/
│   ├── extractor.py        engine trích xuất
│   ├── gazetteer.py        tra danh mục chịu sai lệch dấu/hoa thường/viết tắt
│   ├── converter.py        ánh xạ địa chỉ cũ -> sau sáp nhập 1/7/2025
│   ├── ner.py              nhánh hybrid
│   ├── schemas.py          hợp đồng dữ liệu (pydantic)
│   ├── report.py           dựng workbook Excel
│   ├── weights.py          resolve path weight
│   └── web/
│       ├── api.py          FastAPI: extract[/hybrid], convert[/hybrid],
│       │                   extract_and_convert[/hybrid], extract[.xlsx|…]
│       ├── ui.py           giao diện tự kiểm thử (Gradio)
│       └── main.py         điểm vào: API + UI trên cùng cổng
└── tests/smoke_test.py     nghiệm thu sau deploy (53 slim / 56 ner)
```

## Ghi chú khi build sau proxy doanh nghiệp

Mạng có chặn/giải mã TLS thì pip trong container sẽ báo
`CERTIFICATE_VERIFY_FAILED`. Hai cách xử lý:

```bash
# 1. Bỏ qua verify cho PyPI (nhanh, chỉ dùng khi tin tưởng mạng nội bộ)
docker build -f deploy/Dockerfile -t vn-address:1.0.0 \
  --build-arg PIP_EXTRA_ARGS="--trusted-host pypi.org --trusted-host files.pythonhosted.org" .

# 2. Vendor sẵn wheel rồi build offline hoàn toàn (khuyến nghị khi bàn giao)
bash scripts/vendor_wheels.sh
docker build -f deploy/Dockerfile -t vn-address:1.0.0 .   # tự phát hiện wheels/, cài offline
```

Dockerfile đã đặt `PIP_DEFAULT_TIMEOUT=120` và `PIP_RETRIES=10` để chịu được
mạng chậm.

## Đã kiểm chứng

Image `vn-address:1.0.0` build và chạy thật trên máy phát triển:

| | |
|---|---|
| Kích thước image | 153 MB (`docker image inspect`; cột SIZE của `docker images` báo 689 MB vì tính cả tầng nền dùng chung) |
| RAM lúc chạy | ~290 MB |
| Healthcheck | `healthy` |
| `tests/smoke_test.py` | 53 pass (slim) / 56 (ner), 0 fail |
| Giao diện `/ui` | render đúng, không lỗi JS, bảng *Tự kiểm tra* toàn ✅ |
| Weight mount `-v ./weight:/srv/weight:ro` | đọc được trong container |

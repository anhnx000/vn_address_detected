#!/usr/bin/env bash
# Ví dụ gọi API. Đổi HOST nếu deploy ở máy khác.
set -euo pipefail
HOST="${HOST:-http://localhost:8000}"
HERE="$(cd "$(dirname "$0")" && pwd)"

echo "== GET /health"
curl -sS "$HOST/health"; echo

echo; echo "== GET /v1/info  (quy mô danh mục + ý nghĩa status)"
curl -sS "$HOST/v1/info"; echo

echo; echo "== POST /v1/extract  (mặc định: 8 trường cốt lõi)"
curl -sS -X POST "$HOST/v1/extract" \
  -H 'Content-Type: application/json' \
  --data-binary "@$HERE/request.json"; echo

echo; echo "== POST /v1/extract  (slim=false: kèm mã hành chính, toạ độ, thời kỳ)"
curl -sS -X POST "$HOST/v1/extract" \
  -H 'Content-Type: application/json' \
  -d '{"chunks_original":["**[SOURCE]** t : Sau sáp nhập, trụ sở về xã Tam Hợp, Tỉnh Nghệ An."],"options":{"slim":false}}'; echo

echo; echo "== POST /v1/extract.xlsx  (báo cáo Excel cho người không kỹ thuật)"
curl -sS -X POST "$HOST/v1/extract.xlsx" \
  -H 'Content-Type: application/json' \
  --data-binary "@$HERE/request.json" -o bao_cao_dia_chi.xlsx
echo "-> bao_cao_dia_chi.xlsx"

echo; echo "== POST /v1/extract/hybrid  (thêm model NER, bắt địa chỉ không tiền tố)"
curl -sS -X POST "$HOST/v1/extract/hybrid" \
  -H 'Content-Type: application/json' \
  -d '{"chunks_original":["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, Quảng Hưng, Quảng Trạch, Quảng Bình."]}'; echo

echo; echo "== POST /v1/convert  (địa chỉ cũ -> sau sáp nhập 1/7/2025)"
curl -sS -X POST "$HOST/v1/convert" \
  -H 'Content-Type: application/json' \
  -d '{"addresses":["số 1 đường Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội","59 nguyễn sỹ sách, p15, tan binh, hcm"]}'; echo

echo; echo "== POST /v1/convert/hybrid  (trích từ văn bản bằng NER rồi chuyển)"
curl -sS -X POST "$HOST/v1/convert/hybrid" \
  -H 'Content-Type: application/json' \
  -d '{"chunks_original":["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, Quảng Hưng, Quảng Trạch, Quảng Bình."]}'; echo

echo; echo "== POST /v1/extract_and_convert  (trích xuất + chuyển đổi trong 1 lượt)"
curl -sS -X POST "$HOST/v1/extract_and_convert" \
  -H 'Content-Type: application/json' \
  --data-binary "@$HERE/request.json"; echo

echo; echo "== POST /v1/extract_and_convert/hybrid  (1 lượt + NER)"
curl -sS -X POST "$HOST/v1/extract_and_convert/hybrid" \
  -H 'Content-Type: application/json' \
  -d '{"chunks_original":["**[SOURCE]** form : Địa chỉ: số 12 Nguyễn Huệ, Quảng Hưng, Quảng Trạch, Quảng Bình."]}'; echo

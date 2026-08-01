# Vietnam Address Extraction — API + web UI tự kiểm thử
#
# Engine thuần regex + gazetteer hành chính: KHÔNG cần torch/transformers/GPU.
# Toàn bộ "weight" là danh mục hành chính ~11MB đi kèm gói vietnamadminunits,
# nên image gọn và khởi động trong ~1 giây.
#
#   docker build -f deploy/Dockerfile -t vn-address:1.5.0-slim .   (chạy ở GỐC REPO)
#   docker run --rm -p 8000:8000 vn-address:1.5.0-slim
#
# Bản NER + GPU (cần nvidia-container-toolkit trên host):
#   docker build -f deploy/Dockerfile -t vn-address:1.5.0-ner --build-arg VARIANT=ner .
#   docker run --rm --gpus all -p 8000:8000 -v "$PWD/weight:/srv/weight:ro" \
#     -e WEIGHT_DIR=/srv/weight -e HF_HOME=/srv/weight/hf -e WORKERS=1 \
#     vn-address:1.5.0-ner

FROM python:3.11-slim AS base

ARG VARIANT=slim
# Bản ner: cu130 (GPU, khớp torch==2.13.0) | cpu.
# Host driver >= CUDA 13.x khuyến nghị; RTX 50-series dùng cu128/cu130.
ARG TORCH_CUDA=cu130

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    PORT=8000 \
    WORKERS=2 \
    ENABLE_UI=1 \
    GRADIO_ANALYTICS_ENABLED=False \
    HF_HUB_DISABLE_TELEMETRY=1 \
    WEIGHT_DIR=/srv/weight \
    HF_HOME=/srv/weight/hf \
    HF_HUB_OFFLINE=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility

WORKDIR /srv

# Tham số thoát hiểm cho mạng doanh nghiệp có chặn/giải mã TLS:
#   docker build --build-arg PIP_EXTRA_ARGS="--trusted-host pypi.org --trusted-host files.pythonhosted.org" .
ARG PIP_EXTRA_ARGS=""

# Cài phụ thuộc trước, tách khỏi mã nguồn để tận dụng cache tầng build.
# Nếu thư mục wheels/ có sẵn gói thì cài offline — xem scripts/vendor_wheels.sh.
# Phụ thuộc khai báo ở pyproject.toml (một nơi duy nhất, dùng chung với bench/).
# Build context là GỐC REPO, không phải deploy/ — xem docker-compose.yaml.
COPY pyproject.toml ./
COPY src/ ./src/
COPY deploy/wheels/ /tmp/wheels/
RUN set -eu; \
    if [ "$VARIANT" = "ner" ]; then EXTRA=".[ner]"; else EXTRA="."; fi; \
    if ls /tmp/wheels/*.whl >/dev/null 2>&1; then \
        echo ">> cài offline từ wheels/"; \
        pip install --no-index --find-links=/tmp/wheels "$EXTRA"; \
    else \
        echo ">> cài từ PyPI (VARIANT=$VARIANT TORCH_CUDA=$TORCH_CUDA)"; \
        if [ "$VARIANT" = "ner" ]; then \
            if [ "$TORCH_CUDA" = "cpu" ]; then \
                TORCH_IDX=https://download.pytorch.org/whl/cpu; \
            else \
                TORCH_IDX=https://download.pytorch.org/whl/$TORCH_CUDA; \
            fi; \
            echo ">> torch index: $TORCH_IDX"; \
            pip install $PIP_EXTRA_ARGS --index-url "$TORCH_IDX" "torch==2.13.0"; \
        fi; \
        pip install $PIP_EXTRA_ARGS "$EXTRA"; \
    fi; \
    rm -rf /tmp/wheels; \
    if [ "$VARIANT" = "ner" ]; then \
        python -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda)"; \
    fi

# KHÔNG nhúng weight vào image — mount từ ngoài lúc chạy.
RUN mkdir -p /srv/weight
VOLUME ["/srv/weight"]

RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /srv
USER appuser

EXPOSE 8000

RUN python -c "from vnaddress import extractor as E; \
    assert E.extract(['**[SOURCE]** t : Trụ sở tại phường Điện Biên, quận Ba Đình, Hà Nội.'])['locations'], \
    'gazetteer không nạp được'; print('self-check OK')"

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,os,sys; \
    sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/health', timeout=4).status==200 else 1)"

CMD ["sh", "-c", "exec uvicorn vnaddress.web.main:app --host 0.0.0.0 --port ${PORT} --workers ${WORKERS}"]

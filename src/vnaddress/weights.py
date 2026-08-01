"""Đường dẫn weight gắn từ ngoài — KHÔNG nhúng trong image.

Bố cục thư mục (mount vào ``WEIGHT_DIR``, mặc định ``/srv/weight``)::

    weight/
      gliner_multi-v2.1/     # weight GLiNER (local_dir)
      hf/                    # HF_HOME: tokenizer microsoft/mdeberta-v3-base, …
      README.md

Biến môi trường
---------------
``WEIGHT_DIR``
    Thư mục weight gắn từ host. Mặc định ``/srv/weight`` (trong container)
    hoặc ``./weight`` khi chạy local nếu ``/srv/weight`` không tồn tại.

``NER_MODEL_DIR``
    Path tuyệt đối tới thư mục model NER. Nếu set thì dùng thẳng, bỏ qua
    các bước tìm bên dưới.

``NER_MODEL``
    Tên thư mục con dưới ``WEIGHT_DIR`` (vd ``gliner_multi-v2.1``), hoặc
    path tuyệt đối, hoặc HF hub id (``urchade/gliner_multi-v2.1``) khi chưa
    có bản local.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_NER_FOLDER = "gliner_multi-v2.1"
DEFAULT_HF_ID = "urchade/gliner_multi-v2.1"


def weight_dir() -> Path:
    """Thư mục weight gắn từ ngoài."""
    raw = os.getenv("WEIGHT_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    # container mặc định
    srv = Path("/srv/weight")
    if srv.is_dir():
        return srv.resolve()
    # chạy local từ deploy/
    local = Path(__file__).resolve().parents[1] / "weight"
    return local.resolve()


def ensure_hf_home() -> Path:
    """Gắn ``HF_HOME`` vào ``WEIGHT_DIR/hf`` nếu chưa set — tokenizer nằm đây."""
    hf = os.getenv("HF_HOME", "").strip()
    if hf:
        path = Path(hf).expanduser().resolve()
    else:
        path = weight_dir() / "hf"
        os.environ["HF_HOME"] = str(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_ner_model() -> str:
    """Path local tới weight NER, hoặc HF hub id nếu chưa có bản local.

    Thứ tự ưu tiên:
      1. ``NER_MODEL_DIR`` (path tuyệt đối / tương đối)
      2. ``NER_MODEL`` nếu là path tồn tại trên đĩa
      3. ``WEIGHT_DIR / NER_MODEL`` (mặc định ``WEIGHT_DIR/gliner_multi-v2.1``)
      4. HF hub id ``urchade/gliner_multi-v2.1`` (đọc qua ``HF_HOME``)
    """
    ensure_hf_home()

    override = os.getenv("NER_MODEL_DIR", "").strip()
    if override:
        p = Path(override).expanduser().resolve()
        if not p.is_dir():
            raise FileNotFoundError(
                f"NER_MODEL_DIR={p} không tồn tại hoặc không phải thư mục. "
                f"Đặt weight vào {weight_dir() / DEFAULT_NER_FOLDER} "
                f"(xem weight/README.md).")
        return str(p)

    name = os.getenv("NER_MODEL", DEFAULT_NER_FOLDER).strip() or DEFAULT_NER_FOLDER
    as_path = Path(name).expanduser()
    if as_path.is_dir():
        return str(as_path.resolve())

    under_weight = weight_dir() / name
    if under_weight.is_dir():
        return str(under_weight.resolve())

    # alias phổ biến: NER_MODEL=urchade/gliner_multi-v2.1 nhưng đã tải local
    local_default = weight_dir() / DEFAULT_NER_FOLDER
    if local_default.is_dir():
        return str(local_default.resolve())

    # chưa có local → để GLiNER tự lấy qua HF hub (cần mạng hoặc HF_HOME có sẵn)
    if "/" in name and not name.startswith((".", "/")):
        return name
    return DEFAULT_HF_ID


def describe() -> dict:
    """Tóm tắt cấu hình weight — dùng cho /v1/info hoặc log khởi động."""
    wd = weight_dir()
    try:
        model = resolve_ner_model()
        local = Path(model).is_dir()
    except FileNotFoundError as e:
        model, local = str(e), False
    return {
        "weight_dir": str(wd),
        "hf_home": os.getenv("HF_HOME", ""),
        "ner_model": model,
        "ner_model_local": local,
        "ner_model_dir_env": os.getenv("NER_MODEL_DIR", "") or None,
    }

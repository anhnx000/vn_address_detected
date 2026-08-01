"""Điểm vào của service: API + giao diện tự kiểm thử trên CÙNG một cổng.

    uvicorn vnaddress.web.main:app --host 0.0.0.0 --port 8000

    /            -> chuyển tới /ui
    /ui          -> giao diện tự kiểm thử
    /docs        -> OpenAPI
    /v1/extract  -> API
"""

from __future__ import annotations

import os

from .api import app

if os.getenv("ENABLE_UI", "1") not in ("0", "false", "False"):
    import gradio as gr

    from .ui import build_ui

    app = gr.mount_gradio_app(app, build_ui(), path="/ui")

__all__ = ["app"]

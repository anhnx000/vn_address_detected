"""Đường dẫn chuẩn trong repo, tính từ vị trí file này chứ không từ CWD.

Các script trong ``bench/`` và ``tools/`` dùng chung, để chạy ở đâu cũng ra
cùng một chỗ:

    python -m bench.report500          # từ gốc repo
    python -m bench.report500          # từ thư mục khác cũng được
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent

#: Dữ liệu viết tay, có trong repo — ground truth, không sinh lại được.
DATA = ROOT / "data"

#: Sản phẩm sinh ra từ ``tools/`` — xoá thoải mái, chạy lại là có.
BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)

TESTCASES = DATA / "testcases.json"
FAILCASES = DATA / "failcases.json"
SAMPLE_INPUT = DATA / "sample_input.json"

BENCHMARK_500 = BUILD / "benchmark500.json"
BENCHMARK_HARD = BUILD / "benchmark_hard.json"
BENCHMARK_MESSY = BUILD / "benchmark_messy.json"

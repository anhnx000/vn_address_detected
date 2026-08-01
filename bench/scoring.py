"""Chấm điểm span dùng chung cho các script đo trong ``bench/``.

Trước đây ``eval_testcases.py`` và ``report500.py`` mỗi bên tự cài lại cùng một
phép so khớp — cùng khoá ``(chunk_index, start, end)``, cùng danh sách trường,
cùng công thức P/R/F1 — nên hai bên có thể lệch nhau lúc sửa. Gom về đây.

Quy ước chấm: một bản ghi coi là KHỚP khi trùng đúng vị trí ký tự. Khớp vị trí
rồi mới so từng trường; lệch trường vẫn tính là true positive nhưng bị ghi nhận
riêng ở ``field_errors`` — bỏ sót một địa chỉ nghiêm trọng hơn là ghi sai tên
phường của địa chỉ đã tìm ra.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

#: Các trường được so khi hai bản ghi đã khớp vị trí.
FIELDS = ["ward", "value", "status", "district", "province",
          "chunk_index", "start_position", "end_position"]


def key(record: dict) -> tuple:
    """Khoá định danh một bản ghi: vị trí ký tự trong chunk."""
    return (record["chunk_index"], record["start_position"],
            record["end_position"])


@dataclass
class CaseResult:
    """Kết quả so khớp của MỘT case."""

    got_by: dict
    exp_by: dict
    missing: set = field(default_factory=set)
    spurious: set = field(default_factory=set)
    diffs: list = field(default_factory=list)

    @property
    def perfect(self) -> bool:
        return not (self.missing or self.spurious or self.diffs)

    @property
    def n_matched(self) -> int:
        return len(self.exp_by) - len(self.missing)

    @property
    def verdict(self) -> str:
        """Nhãn tiếng Việt, xếp theo mức nghiêm trọng giảm dần."""
        if self.perfect:
            return "ĐÚNG"
        if self.missing:
            return "BỎ SÓT"
        if self.diffs:
            return "LỆCH TRƯỜNG"
        return "THỪA"


def compare(got: list, expected: list) -> CaseResult:
    """So bản ghi trả về với đáp án của một case."""
    got_by = {key(r): r for r in got}
    exp_by = {key(r): r for r in expected}
    res = CaseResult(got_by=got_by, exp_by=exp_by,
                     missing=exp_by.keys() - got_by.keys(),
                     spurious=got_by.keys() - exp_by.keys())
    for k in sorted(exp_by.keys() & got_by.keys()):
        for f in FIELDS:
            if exp_by[k][f] != got_by[k][f]:
                res.diffs.append((k, f, exp_by[k][f], got_by[k][f]))
    return res


class Tally:
    """Cộng dồn TP/FP/FN và số lần lệch từng trường qua nhiều case."""

    def __init__(self):
        self.tp = self.fp = self.fn = 0
        self.n_cases = self.n_perfect = 0
        self.field_errors = {f: 0 for f in FIELDS}

    def add(self, res: CaseResult) -> CaseResult:
        self.tp += res.n_matched
        self.fn += len(res.missing)
        self.fp += len(res.spurious)
        self.n_cases += 1
        self.n_perfect += res.perfect
        for _, f, _, _ in res.diffs:
            self.field_errors[f] += 1
        return res

    @property
    def prf(self) -> tuple[float, float, float]:
        prec = self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0
        rec = self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        return prec, rec, f1

    @property
    def bad_fields(self) -> dict:
        return {f: n for f, n in self.field_errors.items() if n}

    def summary(self, digits: int = 3) -> str:
        prec, rec, f1 = self.prf
        return (f"case đúng hoàn toàn : {self.n_perfect}/{self.n_cases}\n"
                f"span                : TP={self.tp} FP={self.fp} "
                f"FN={self.fn}  P={prec:.{digits}f} R={rec:.{digits}f} "
                f"F1={f1:.{digits}f}")


def load_cases(path: str | Path) -> list:
    """Đọc file case; báo lỗi rõ ràng nếu là file sinh ra mà chưa sinh."""
    path = Path(path)
    if not path.exists():
        raise SystemExit(
            f"không có {path}\n"
            f"  (đường dẫn tính theo thư mục hiện tại — chạy từ GỐC REPO)\n"
            f"  bộ đo nằm trong build/ và không commit — sinh lại bằng:\n"
            f"    python -m tools.make_benchmark500\n"
            f"    python -m tools.make_hard\n"
            f"    python -m tools.make_messy")
    return json.loads(path.read_text(encoding="utf-8"))


def print_diff_lines(res: CaseResult, indent: str = "      ") -> None:
    """In chi tiết THIẾU / THỪA / LỆCH cho một case."""
    for k in sorted(res.missing):
        print(f"{indent}THIẾU   chunk{k[0]} [{k[1]}:{k[2]}] "
              f"{res.exp_by[k]['value']!r}")
    for k in sorted(res.spurious):
        r = res.got_by[k]
        print(f"{indent}THỪA    chunk{k[0]} [{k[1]}:{k[2]}] {r['value']!r} "
              f"({r['status']})")
    for k, f, exp, got in res.diffs:
        print(f"{indent}LỆCH    chunk{k[0]} [{k[1]}:{k[2]}] {f}: "
              f"expected {exp!r} got {got!r}")

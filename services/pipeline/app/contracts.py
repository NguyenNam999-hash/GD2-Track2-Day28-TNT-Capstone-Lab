"""Chạy hợp đồng dữ liệu YAML: mỗi kiểm tra là SQL chọn dòng vi phạm; số dòng = số vi phạm."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import yaml


@dataclass
class CheckResult:
    id: str
    dataset: str
    description: str
    violations: int
    sample: list[dict]

    def as_dict(self) -> dict:
        return {"id": self.id, "dataset": self.dataset, "description": self.description,
                "violations": self.violations}


def load_contract(path: Path) -> dict:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not spec or "datasets" not in spec:
        raise ValueError(f"hợp đồng không hợp lệ: {path}")
    return spec


def run_contract(con: duckdb.DuckDBPyConnection, spec: dict, sample_rows: int = 50) -> list[CheckResult]:
    results: list[CheckResult] = []
    for ds in spec["datasets"]:
        for check in ds["quality"]:
            sql = check["violations"].strip().rstrip(";")
            n = con.execute(f"SELECT count(*) FROM ({sql}) AS v").fetchone()[0]
            sample: list[dict] = []
            if n:
                cur = con.execute(f"SELECT * FROM ({sql}) AS v LIMIT {int(sample_rows)}")
                cols = [d[0] for d in cur.description]
                sample = [dict(zip(cols, row)) for row in cur.fetchall()]
            results.append(CheckResult(check["id"], ds["name"], check.get("description", ""), int(n), sample))
    return results

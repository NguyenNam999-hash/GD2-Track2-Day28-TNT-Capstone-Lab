"""CLI: python -m datagen [--seed N] [--accounts N --orders N --requests N] [--out DIR] [--load]

  (mặc định)  in checksum của bộ dữ liệu
  --out DIR   ghi accounts/orders/credit_requests dưới dạng JSON Lines
  --load      nạp vào Postgres (biến môi trường PG*), bỏ qua nếu bảng đã có dữ liệu
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .generator import Scale, checksum, generate


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="datagen")
    p.add_argument("--seed", type=int, default=int(os.environ.get("DATA_SEED", "28")))
    p.add_argument("--accounts", type=int, default=int(os.environ.get("DATA_ACCOUNTS", "240")))
    p.add_argument("--orders", type=int, default=int(os.environ.get("DATA_ORDERS", "2400")))
    p.add_argument("--requests", type=int, default=int(os.environ.get("DATA_REQUESTS", "320")))
    p.add_argument("--out")
    p.add_argument("--load", action="store_true")
    args = p.parse_args(argv)

    data = generate(args.seed, Scale(args.accounts, args.orders, args.requests))
    digest = checksum(data)
    print(f"seed={args.seed} accounts={len(data['accounts'])} orders={len(data['orders'])} "
          f"credit_requests={len(data['credit_requests'])} sha256={digest}")

    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for table, rows in data.items():
            with open(out / f"{table}.jsonl", "w", encoding="utf-8", newline="\n") as fh:
                for row in rows:
                    fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    if args.load:
        from .seed import load
        return load(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())

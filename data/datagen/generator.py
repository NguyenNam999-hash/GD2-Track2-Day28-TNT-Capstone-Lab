"""Bộ sinh dữ liệu CRM/ERP có tính xác định.

Cùng `seed` (và cùng tham số quy mô) -> cùng bytes -> cùng checksum.
Chỉ dùng `random.Random(seed)` cục bộ, không đọc đồng hồ hệ thống, không dùng
dict/set có thứ tự không xác định.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# Trần hạn mức theo phân khúc (VND) - khớp docs/DATA-SPEC.md và hợp đồng dữ liệu.
SEGMENT_CAPS = {"sme": 400_000_000, "mid": 2_000_000_000, "enterprise": 10_000_000_000}
SEGMENT_FLOOR = {"sme": 50_000_000, "mid": 400_000_000, "enterprise": 2_000_000_000}
SEGMENT_WEIGHTS = (("sme", 60), ("mid", 28), ("enterprise", 12))
STATUS_WEIGHTS = (("active", 80), ("paused", 8), ("pending", 12))
ORDER_STATUS_WEIGHTS = (("draft", 15), ("confirmed", 40), ("paid", 45))
REQUEST_STATUS_WEIGHTS = (("submitted", 40), ("approved", 40), ("rejected", 20))
# khoảng giá trị đơn hàng theo phân khúc (VND, bội của 1.000.000)
ORDER_RANGE = {
    "sme": (5_000_000, 150_000_000),
    "mid": (20_000_000, 600_000_000),
    "enterprise": (100_000_000, 3_000_000_000),
}
MILLION = 1_000_000

REGIONS = (
    "Hà Nội", "TP. Hồ Chí Minh", "Đà Nẵng", "Hải Phòng",
    "Cần Thơ", "Bình Dương", "Đồng Nai", "Quảng Ninh",
)
FORMS = ("Công ty TNHH", "Công ty Cổ phần", "Công ty TNHH MTV", "Tập đoàn")
INDUSTRIES = (
    "Thương mại", "Vận tải", "Xây dựng", "Thực phẩm", "Điện tử", "Dược phẩm",
    "Logistics", "Dệt may", "Nông sản", "Cơ khí", "Năng lượng", "Công nghệ",
    "Du lịch", "Bao bì", "Thủy sản", "Vật liệu xây dựng", "Nội thất", "Giáo dục",
)
NAMES = (
    "Hưng Thịnh", "Đại Phát", "Minh Long", "An Khang", "Phú Quý", "Thành Công",
    "Việt Tiến", "Hoàng Gia", "Bảo Minh", "Tân Hòa", "Đông Á", "Sao Mai",
    "Kim Long", "Phương Nam", "Hải Âu", "Thăng Long", "Trường Sơn", "Á Châu",
    "Nam Việt", "Bắc Hà", "Hòa Bình", "Lạc Hồng", "Gia Phát", "Quang Minh",
    "Tây Nguyên", "Cửu Long", "Thái Dương", "Hồng Hà", "Ngọc Lan", "Vạn Phúc",
)
REASONS = (
    "Mở rộng đơn hàng theo mùa vụ",
    "Tăng nhu cầu nhập hàng quý tới",
    "Bổ sung vốn lưu động cho chương trình khuyến mại",
    "Khách hàng ký thêm hợp đồng cung ứng dài hạn",
    "Chuẩn bị đơn hàng lớn cuối năm",
    "Mở thêm chi nhánh mới tại khu vực lân cận",
    "Thanh toán đúng hạn nhiều kỳ liên tiếp, đề nghị nâng hạn mức",
)

# Cửa sổ thời gian cố định (không phụ thuộc đồng hồ máy) để dữ liệu bất biến theo seed.
BASE_TIME = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
WINDOW_SECONDS = 163 * 24 * 3600  # tới khoảng 10/12/2026


@dataclass(frozen=True)
class Scale:
    accounts: int = 240
    orders: int = 2400
    requests: int = 320


def _weighted(rng: random.Random, pairs) -> str:
    total = sum(w for _, w in pairs)
    pick = rng.randrange(total)
    for value, weight in pairs:
        if pick < weight:
            return value
        pick -= weight
    return pairs[-1][0]


def _round_million(value: int) -> int:
    return max(MILLION, (value // MILLION) * MILLION)


def _ts(rng: random.Random, floor_seconds: int = 0) -> str:
    offset = floor_seconds + rng.randrange(WINDOW_SECONDS - floor_seconds)
    return (BASE_TIME + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def generate(seed: int = 28, scale: Scale = Scale()) -> dict[str, list[dict]]:
    """Trả về {"accounts": [...], "orders": [...], "credit_requests": [...]}."""
    if scale.accounts < 1:
        raise ValueError("accounts phải >= 1")
    rng = random.Random(f"day28-data-{seed}")

    accounts: list[dict] = []
    used_names: set[str] = set()
    for i in range(scale.accounts):
        segment = _weighted(rng, SEGMENT_WEIGHTS)
        lo, hi = SEGMENT_FLOOR[segment], SEGMENT_CAPS[segment]
        credit = _round_million(rng.randrange(lo, hi + 1))
        credit = min(credit, hi)
        while True:
            name = f"{rng.choice(FORMS)} {rng.choice(INDUSTRIES)} {rng.choice(NAMES)}"
            if name not in used_names:
                used_names.add(name)
                break
            # va chạm: thêm hậu tố xác định để tên luôn duy nhất mà vòng lặp vẫn kết thúc
            if len(used_names) > len(FORMS) * len(INDUSTRIES) * len(NAMES) // 2:
                name = f"{name} {i + 1}"
                used_names.add(name)
                break
        accounts.append({
            "id": f"C-{1001 + i}",
            "display_name": name,
            "region": rng.choice(REGIONS),
            "segment": segment,
            "status": _weighted(rng, STATUS_WEIGHTS),
            "credit_vnd": credit,
            "updated_at": _ts(rng),
        })

    by_id = {a["id"]: a for a in accounts}
    orders: list[dict] = []
    for i in range(scale.orders):
        acc = accounts[rng.randrange(len(accounts))]
        lo, hi = ORDER_RANGE[acc["segment"]]
        orders.append({
            "id": f"O-{100001 + i}",
            "account_id": acc["id"],
            "amount_vnd": _round_million(rng.randrange(lo, hi + 1)),
            "status": _weighted(rng, ORDER_STATUS_WEIGHTS),
            "updated_at": _ts(rng),
        })

    requests: list[dict] = []
    for i in range(scale.requests):
        acc = accounts[rng.randrange(len(accounts))]
        cap = SEGMENT_CAPS[by_id[acc["id"]]["segment"]]
        # đề nghị nâng tối đa 40% trần phân khúc nên luôn trong giới hạn hệ thống
        requested = _round_million(rng.randrange(MILLION, max(2 * MILLION, int(cap * 0.4))))
        requests.append({
            "id": f"R-{100001 + i}",
            "account_id": acc["id"],
            "requested_vnd": requested,
            "reason": rng.choice(REASONS),
            "status": _weighted(rng, REQUEST_STATUS_WEIGHTS),
            "idempotency_key": f"seed-{seed}-{100001 + i}",
            "updated_at": _ts(rng),
        })
    return {"accounts": accounts, "orders": orders, "credit_requests": requests}


def checksum(data: dict[str, list[dict]]) -> str:
    """SHA-256 trên biểu diễn JSON chuẩn hóa (khóa sắp xếp, không khoảng trắng thừa)."""
    h = hashlib.sha256()
    for table in sorted(data):
        h.update(table.encode())
        for row in data[table]:
            h.update(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
            h.update(b"\n")
    return h.hexdigest()

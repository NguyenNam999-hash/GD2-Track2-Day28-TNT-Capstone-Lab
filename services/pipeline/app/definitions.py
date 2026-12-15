"""Định nghĩa nghiệp vụ dùng chung cho Gold, serving và tài liệu (ghi rõ trong docs/DATA-PIPELINE.md).

confirmed_total_vnd = tổng amount_vnd của đơn có status thuộc CONFIRMED_ORDER_STATUSES.
open_requests       = số yêu cầu hạn mức có status thuộc OPEN_REQUEST_STATUSES.
"""
CONFIRMED_ORDER_STATUSES = ("confirmed", "paid")
OPEN_REQUEST_STATUSES = ("submitted",)

# topic Debezium -> (tên bảng logic, tiền tố id)
TOPICS = {
    "vin.crm.accounts": ("accounts", "C"),
    "vin.erp.orders": ("orders", "O"),
    "vin.erp.credit_requests": ("credit_requests", "R"),
}
VALID_OPS = ("c", "u", "d", "r")


def sql_in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + ")"

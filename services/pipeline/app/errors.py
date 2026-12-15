class ContractViolation(Exception):
    """Vi phạm hợp đồng dữ liệu -> HTTP 422 (Airflow không retry)."""

    def __init__(self, message: str, failed: list[dict]):
        super().__init__(message)
        self.message = message
        self.failed = failed


class PreconditionFailed(Exception):
    """Bước điều kiện tiên quyết chưa đạt (vd. gold khi contract chưa đạt) -> HTTP 409."""


class UpstreamError(Exception):
    """Lỗi từ phụ thuộc ngoài (Kafka/LiteLLM/Qdrant) -> HTTP 502."""

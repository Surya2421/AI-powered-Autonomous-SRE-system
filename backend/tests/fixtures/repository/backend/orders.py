"""Test-only order service fixture used by Company Brain automated tests."""


class OrderTimeoutError(RuntimeError):
    """Raised when the order provider exceeds the configured timeout."""


def calculate_order_total(items: list[dict[str, float]]) -> float:
    return sum(item["price"] * item.get("quantity", 1) for item in items)


async def submit_order(order_id: str, timeout_seconds: int) -> dict[str, str]:
    if timeout_seconds < 1:
        raise OrderTimeoutError(f"order {order_id} timeout must be positive")
    return {"order_id": order_id, "status": "submitted"}

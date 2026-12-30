"""Checkout retries a payment when the provider's response times out."""

def checkout(cfg, emit, provider):
    completed = False
    for attempt in range(1, cfg["max_attempts"] + 1):
        emit("orders", "payment.request", attempt=attempt, order_id="ORD-101")
        key = "checkout-ORD-101" if cfg["idempotency"] else None
        try:
            provider.charge("ORD-101", 2499, idempotency_key=key)
        except TimeoutError:
            emit("orders", "payment.timeout", attempt=attempt)
            continue
        completed = True
        emit("orders", "checkout.completed", order_id="ORD-101")
        break
    return {"order_id": "ORD-101", "completed": completed}

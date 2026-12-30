"""Payment provider commits a charge before sending its response."""

def checkout(cfg, emit):
    charges = []
    completed = False
    for attempt in range(1, cfg["max_attempts"] + 1):
        emit("orders", "payment.request", attempt=attempt, order_id="ORD-101")
        reused = cfg["idempotency"] and bool(charges)
        if not reused:
            charges.append({"order_id": "ORD-101", "amount_cents": 2499})
        emit("payments", "payment.committed", attempt=attempt, reused=reused)
        delay = cfg["first_response_delay_ms"] if attempt == 1 else 0
        if delay > cfg["timeout_ms"]:
            emit("orders", "payment.timeout", attempt=attempt)
            continue
        completed = True
        emit("orders", "checkout.completed", order_id="ORD-101")
        break
    return {"order_id": "ORD-101", "completed": completed,
            "charge_count": len(charges), "charged_cents": sum(c["amount_cents"] for c in charges)}

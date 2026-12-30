"""Simulated external services. ShopLab code calls them, but ReproIQ fixes cannot edit them."""


class PaymentProvider:
    """Commits a charge before it responds, like a real payment gateway."""

    def __init__(self, emit, first_response_delay_ms, timeout_ms):
        self._emit = emit
        self._delays = [first_response_delay_ms]
        self._timeout_ms = timeout_ms
        self._ledger = []
        self._keys = set()

    def charge(self, order_id, amount_cents, idempotency_key=None):
        """Charge once per idempotency key. Raises TimeoutError when the response arrives late."""
        reused = idempotency_key is not None and idempotency_key in self._keys
        if not reused:
            self._ledger.append({"order_id": order_id, "amount_cents": amount_cents})
            if idempotency_key is not None:
                self._keys.add(idempotency_key)
        self._emit("payments", "payment.committed", order_id=order_id, reused=reused)
        if (self._delays.pop() if self._delays else 0) > self._timeout_ms:
            raise TimeoutError("The payment provider did not respond in time.")
        return {"order_id": order_id, "amount_cents": amount_cents}


class PriceDatabase:
    def __init__(self, emit, prices):
        self._emit = emit
        self._prices = dict(prices)
        self._writes = 0

    def read(self, sku):
        self._emit("catalog", "price.database_read", sku=sku)
        return self._prices[sku]

    def write(self, sku, price_cents):
        self._prices[sku] = price_cents
        self._writes += 1
        self._emit("catalog", "price.updated", sku=sku, price_cents=price_cents)


class InventoryService:
    def __init__(self, emit, stock):
        self._emit = emit
        self._stock = dict(stock)

    def reserve(self, sku, quantity=1):
        self._stock[sku] -= quantity
        self._emit("inventory", "stock.reserved", sku=sku, quantity=quantity)

    def release(self, sku, quantity=1):
        self._stock[sku] += quantity
        self._emit("inventory", "stock.released", sku=sku, quantity=quantity)


class OrderStore:
    def __init__(self, emit, fail_writes):
        self._emit = emit
        self._fail_writes = fail_writes
        self._orders = []

    def save(self, order_id, sku):
        """Raises ConnectionError when the store is unavailable."""
        if self._fail_writes:
            self._emit("orders", "order.write_failed", code="TEMP_UNAVAILABLE")
            raise ConnectionError("The order store is temporarily unavailable.")
        self._orders.append({"order_id": order_id, "sku": sku})
        self._emit("orders", "order.created", order_id=order_id)

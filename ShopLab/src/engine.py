"""Deterministic experiment interface: every invocation starts clean."""
from .payments import checkout
from .catalog import price_update
from .inventory import place_order
from .external import InventoryService, OrderStore, PaymentProvider, PriceDatabase

WORKFLOWS = {
    "checkout": (checkout, {"max_attempts": 1, "timeout_ms": 2000,
                            "first_response_delay_ms": 0, "idempotency": False}),
    "price_update": (price_update, {"cache_enabled": True, "warm_cache": False,
                                    "invalidate_on_write": False}),
    "place_order": (place_order, {"fail_order_write": False, "compensate_on_failure": False}),
}

def run(workflow, overrides=None):
    if workflow not in WORKFLOWS:
        raise ValueError("Unknown workflow")
    fn, defaults = WORKFLOWS[workflow]
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict):
        raise ValueError("Config must be an object")
    for key, value in overrides.items():
        if key not in defaults or type(value) is not type(defaults[key]):
            raise ValueError(f"Unknown option or invalid type: {key}")
        if type(value) is int and not 0 <= value <= 60000:
            raise ValueError(f"Out-of-range option: {key}")
    cfg = {**defaults, **overrides}
    if workflow == "checkout" and not 1 <= cfg["max_attempts"] <= 5:
        raise ValueError("max_attempts must be 1..5")
    events = []
    def emit(service, event, **fields):
        events.append({"seq": len(events) + 1, "service": service, "event": event, **fields})
    if workflow == "checkout":
        systems = {"provider": PaymentProvider(emit, cfg["first_response_delay_ms"], cfg["timeout_ms"])}
    elif workflow == "price_update":
        systems = {"database": PriceDatabase(emit, {"SKU-42": 5000})}
    else:
        systems = {"inventory": InventoryService(emit, {"SKU-7": 10}),
                   "orders": OrderStore(emit, cfg["fail_order_write"])}
    result = fn(dict(cfg), emit, **systems)
    result = dict(result) if isinstance(result, dict) else {}
    # Evaluate simple, developer-specified business invariants, not LLM judgments.
    # Outcomes come from the external systems' records, not from values the workflow reports.
    if workflow == "checkout":
        ledger = systems["provider"]._ledger
        result.update(charge_count=len(ledger), charged_cents=sum(c["amount_cents"] for c in ledger))
        checks = {"at_most_one_charge": len(ledger) <= 1,
                  "completed_checkout": result.get("completed") is True}
    elif workflow == "price_update":
        database = systems["database"]
        result["stored_price_cents"] = database._prices["SKU-42"]
        checks = {"price_consistent": database._writes > 0 and
                  result["stored_price_cents"] == result.get("displayed_price_cents")}
    else:
        created = bool(systems["orders"]._orders)
        result.update(initial_stock=10, final_stock=systems["inventory"]._stock["SKU-7"],
                      order_created=created)
        checks = {"stock_consistent": result["final_stock"] == 10 - int(created)}
    return {"workflow": workflow, "config": cfg, "result": result,
            "checks": checks, "events": events}

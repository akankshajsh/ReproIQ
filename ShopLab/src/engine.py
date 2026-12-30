"""Deterministic experiment interface: every invocation starts clean."""
from .payments import checkout
from .catalog import price_update
from .inventory import place_order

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
    result = fn(cfg, emit)
    # Evaluate simple, developer-specified business invariants, not LLM judgments.
    if workflow == "checkout":
        checks = {"at_most_one_charge": result["charge_count"] <= 1,
                  "completed_checkout": result["completed"]}
    elif workflow == "price_update":
        checks = {"price_consistent": result["stored_price_cents"] == result["displayed_price_cents"]}
    else:
        checks = {"stock_consistent": result["final_stock"] ==
                  result["initial_stock"] - int(result["order_created"])}
    return {"workflow": workflow, "config": cfg, "result": result,
            "checks": checks, "events": events}

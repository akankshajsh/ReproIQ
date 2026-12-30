"""Order placement spans an inventory update and an order write."""

def place_order(cfg, emit):
    stock = 10
    order_created = False
    stock -= 1
    emit("inventory", "stock.reserved", sku="SKU-7", quantity=1)
    if cfg["fail_order_write"]:
        emit("orders", "order.write_failed", code="TEMP_UNAVAILABLE")
        if cfg["compensate_on_failure"]:
            stock += 1
            emit("inventory", "stock.released", sku="SKU-7", quantity=1)
    else:
        order_created = True
        emit("orders", "order.created", order_id="ORD-202")
    return {"initial_stock": 10, "final_stock": stock,
            "order_created": order_created, "sku": "SKU-7"}

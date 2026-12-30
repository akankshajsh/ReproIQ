"""Order placement spans an inventory reservation and an order write."""

def place_order(cfg, emit, inventory, orders):
    inventory.reserve("SKU-7")
    try:
        orders.save("ORD-202", "SKU-7")
    except ConnectionError:
        if cfg["compensate_on_failure"]:
            inventory.release("SKU-7")
    return {"sku": "SKU-7"}

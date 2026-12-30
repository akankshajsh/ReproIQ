"""Catalog reads may be served from an in-memory price cache."""

def price_update(cfg, emit):
    database = {"SKU-42": 5000}
    cache = {}
    def read():
        if cfg["cache_enabled"] and "SKU-42" in cache:
            emit("catalog", "price.cache_hit", sku="SKU-42")
            return cache["SKU-42"]
        price = database["SKU-42"]
        if cfg["cache_enabled"]:
            cache["SKU-42"] = price
        emit("catalog", "price.database_read", sku="SKU-42")
        return price
    if cfg["warm_cache"]:
        read()
    database["SKU-42"] = 4200
    emit("catalog", "price.updated", sku="SKU-42", price_cents=4200)
    if cfg["invalidate_on_write"]:
        cache.pop("SKU-42", None)
        emit("catalog", "cache.invalidated", sku="SKU-42")
    shown = read()
    emit("storefront", "price.displayed", sku="SKU-42", price_cents=shown)
    return {"sku": "SKU-42", "stored_price_cents": database["SKU-42"],
            "displayed_price_cents": shown}

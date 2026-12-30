"""Explain a reproduced ShopLab failure and check the proposed fix in isolation."""

from difflib import unified_diff
from pathlib import Path
from shutil import copyfile
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory

from src.agents.shoplab_sandbox import ROOT, simulate


REUSE_CHARGE = ('reused = cfg["idempotency"] and bool(charges)', 'reused = bool(charges)')
PATCHES = {
    "at_most_one_charge": ("payments.py", [REUSE_CHARGE]),
    "completed_checkout": ("payments.py", [
        ('range(1, cfg["max_attempts"] + 1)', 'range(1, max(2, cfg["max_attempts"]) + 1)'),
        REUSE_CHARGE,
    ]),
    "price_consistent": ("catalog.py", [
        ('if cfg["invalidate_on_write"]:', 'if "SKU-42" in cache:'),
    ]),
    "stock_consistent": ("inventory.py", [
        ('        if cfg["compensate_on_failure"]:\n'
         '            stock += 1\n'
         '            emit("inventory", "stock.released", sku="SKU-7", quantity=1)',
         '        stock += 1\n'
         '        emit("inventory", "stock.released", sku="SKU-7", quantity=1)'),
    ]),
}


def test_patch(record: dict, check: str, summary: dict) -> dict:
    """Generate the displayed diff from the same source that runs in the sandbox."""
    filename, edits = PATCHES[check]
    source = ROOT / "ShopLab" / "src"
    with TemporaryDirectory() as tmp:
        repo = Path(tmp).resolve()
        (repo / "src").mkdir()
        for file in source.glob("*.py"):
            if not file.is_symlink():
                copyfile(file, repo / "src" / file.name)
        target = repo / "src" / filename
        before = after = target.read_text(encoding="utf-8")
        for old, new in edits:
            if after.count(old) != 1:
                raise ValueError("The proposed edit no longer matches the source.")
            after = after.replace(old, new)
        path = f"ShopLab/src/{filename}"
        summary["file"] = path
        summary["patch"] = "".join(unified_diff(
            before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"
        ))
        target.write_text(after, encoding="utf-8")
        return simulate(record["workflow"], record["config"], repo=repo)


def summarize_failure(record: dict) -> dict:
    check = record["failed_checks"][0]
    result = record["result"]
    if check == "at_most_one_charge":
        problem = (
            "In ShopLab, the first payment went through, but checkout timed out waiting "
            "for confirmation. Retrying charged the same order again, resulting in "
            f"{result['charge_count']} charges totaling ${result['charged_cents'] / 100:.2f}."
        )
        fix = "Reuse the first charge on every retry within the same checkout, even when the idempotency flag is off."
    elif check == "completed_checkout":
        problem = "ShopLab processed the payment, but checkout timed out before receiving confirmation and left the order incomplete."
        fix = "Allow at least one retry after a timeout and reuse the original charge on that retry."
    elif check == "price_consistent":
        problem = (
            f"ShopLab showed the cached price of ${result['displayed_price_cents'] / 100:.2f} "
            f"for {result['sku']} after the price changed to ${result['stored_price_cents'] / 100:.2f}."
        )
        fix = "Clear the cached price whenever the product price changes so the next visit loads the updated price."
    elif check == "stock_consistent":
        problem = (
            f"ShopLab reserved an item but failed to create the order. Available stock for "
            f"{result['sku']} fell from {result['initial_stock']} to {result['final_stock']}."
        )
        fix = "Release reserved stock whenever an order cannot be saved."
    else:
        return {}

    summary = {"problem": problem, "fix": fix, "verified": False}
    try:
        retry = test_patch(record, check, summary)
    except (OSError, RuntimeError, ValueError, TimeoutExpired):
        return summary
    if retry["checks"] and all(retry["checks"].values()):
        after = retry["result"]
        summary["verified"] = True
        if record["workflow"] == "checkout":
            summary["verification"] = f"Checkout completed with one charge of ${after['charged_cents'] / 100:.2f}."
        elif record["workflow"] == "price_update":
            summary["verification"] = f"The storefront displayed the updated price of ${after['displayed_price_cents'] / 100:.2f}."
        else:
            summary["verification"] = f"Stock returned to {after['final_stock']} units after the order failed."
    return summary

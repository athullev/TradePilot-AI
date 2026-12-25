"""
Phase 7: static read-only boundary over the WHOLE Elliott package and its API router. No module
imports an execution or order service, and no code calls an order, position or account function
(the names may appear only as strings in deny lists and tripwires).
"""
import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2] / "backend"
MODULES = sorted((ROOT / "services" / "elliott_wave").rglob("*.py")) + [ROOT / "api_elliott_wave.py"]
FORBIDDEN_IMPORTS = ("execution_service", "platform_runtime", "order_service", "trade_service", "paper_trading")
FORBIDDEN_CALLS = {"order_send", "order_check", "send_order", "positions_get", "orders_get", "account_info",
                   "order_calc_margin", "order_calc_profit", "login", "history_deals_get", "history_orders_get"}


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_module_never_imports_or_calls_execution(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [a.name for a in node.names]
        else:
            names = []
        for n in names:
            assert not any(f in n for f in FORBIDDEN_IMPORTS), f"{path.name} imports {n}"
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
            assert name not in FORBIDDEN_CALLS, f"{path.name}:{node.lineno} calls {name}"


def test_boundary_covers_the_new_phase_modules():
    names = {p.name for p in MODULES}
    assert {"mt5_isolation.py", "broker_time.py", "run_scanner.py", "controlled_validation.py"} <= names

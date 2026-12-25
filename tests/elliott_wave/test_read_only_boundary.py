"""
Phase 7: static read-only boundary over the WHOLE Elliott package and its API router. No module
imports an execution or order service, and no code calls an order, position or account function
(the names may appear only as strings in deny lists and tripwires).
"""
import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2] / "backend"
MODULES = (sorted((ROOT / "services" / "elliott_wave").rglob("*.py")) + [ROOT / "api_elliott_wave.py"]
           + sorted((ROOT / "services" / "crypto_registry").rglob("*.py")) + [ROOT / "api_crypto_registry.py"]
           + sorted((ROOT / "services" / "crypto_data").rglob("*.py")) + [ROOT / "api_crypto_data.py"])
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


def test_boundary_covers_the_crypto_registry():
    names = {p.name for p in MODULES}
    assert {"classification.py", "registry.py", "api_crypto_registry.py"} <= names


CRYPTO_MODULES = sorted((ROOT / "services" / "crypto_registry").rglob("*.py")) + [ROOT / "api_crypto_registry.py"]
CRYPTO_FORBIDDEN = FORBIDDEN_CALLS | {"symbol_select", "symbols_get", "symbols_total", "symbol_info", "initialize",
                                     "copy_rates_from_pos", "copy_ticks_from", "symbol_info_tick"}


@pytest.mark.parametrize("path", CRYPTO_MODULES, ids=lambda p: p.name)
def test_crypto_registry_never_touches_mt5(path):
    """The registry is fed one discovery result: it never imports MetaTrader5 or calls an MT5 function."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + ([node.module] if isinstance(node, ast.ImportFrom) else [])
            assert not any(n and ("MetaTrader5" in n or "mt5" in n.lower()) for n in names), f"{path.name}: {names}"
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
            assert name not in CRYPTO_FORBIDDEN, f"{path.name}:{node.lineno} calls {name}"


DATA_MODULES = sorted((ROOT / "services" / "crypto_data").rglob("*.py")) + [ROOT / "api_crypto_data.py"]
DATA_FORBIDDEN = FORBIDDEN_CALLS | {"symbol_select", "select", "initialize", "symbols_get", "symbols_total",
                                   "copy_rates_from_pos", "copy_rates_range", "copy_ticks_from", "symbol_info_tick"}


def test_boundary_covers_the_crypto_data_engine():
    names = {p.name for p in MODULES}
    assert {"engine.py", "sources.py", "validation.py", "sessions.py", "run.py", "api_crypto_data.py"} <= names


@pytest.mark.parametrize("path", DATA_MODULES, ids=lambda p: p.name)
def test_crypto_data_engine_reads_only_through_the_port(path):
    """
    The data engine never imports MetaTrader5, never selects a symbol and never calls an MT5 function
    directly: it reads only through MarketDataSource (PortSource -> ReadOnlyMT5Port.rates / .quote).
    Only the operator runner imports the port and its isolation module.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + ([node.module] if isinstance(node, ast.ImportFrom) else [])
            assert not any(n and "MetaTrader5" in n for n in names), f"{path.name}: {names}"
            if path.name != "run.py":
                assert not any(n and ("mt5_port" in n or "mt5_isolation" in n or "mt5_gateway" in n)
                               for n in names), f"{path.name}: {names}"
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
            assert name not in DATA_FORBIDDEN, f"{path.name}:{node.lineno} calls {name}"

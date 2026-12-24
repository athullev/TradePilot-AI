"""
Instrument specification tests.

Futures and CFD specifications must stay separate, CFD specs must come
only from validated MT5 symbol_info() values, and nothing may be guessed.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services import mt5_adapter as adapter_module
from services.instruments import (
    CFD_ANALYSIS_PARAMETERS,
    CFD_BROKER_SYMBOLS,
    FUTURES_ANALYSIS_PARAMETERS,
    FUTURES_SPECS,
    CfdSpecRegistry,
    canonical_cfd_symbol,
    cfd_spec_registry,
    validate_cfd_symbol_info,
)
from services.mt5_adapter import MT5MarketDataAdapter
from services.mt5_poller import MT5MarketDataPoller


def info(tick=0.01, point=0.01, digits=2, trade_mode=4, **extra):
    return SimpleNamespace(
        trade_tick_size=tick,
        point=point,
        digits=digits,
        trade_mode=trade_mode,
        **extra,
    )


# --------------------------------------------------
# FUTURES AND CFDs ARE SEPARATE
# --------------------------------------------------

def test_futures_specs_are_exchange_facts():
    assert FUTURES_SPECS["NQ"].tick_size == 0.25
    assert FUTURES_SPECS["YM"].tick_size == 1.0
    assert set(FUTURES_SPECS) == {"NQ", "YM"}


def test_cfd_symbols_have_no_futures_spec():
    for broker_symbol, canonical in CFD_BROKER_SYMBOLS.items():
        assert broker_symbol not in FUTURES_SPECS
        assert canonical not in FUTURES_SPECS


def test_analysis_parameters_are_separate_tables():
    assert set(FUTURES_ANALYSIS_PARAMETERS) == {"NQ", "YM"}
    assert set(CFD_ANALYSIS_PARAMETERS) == set(CFD_BROKER_SYMBOLS)
    assert not set(FUTURES_ANALYSIS_PARAMETERS) & set(CFD_ANALYSIS_PARAMETERS)


def test_broker_symbol_mapping_matches_adapter():
    assert MT5MarketDataAdapter.SYMBOL_MAPPING == CFD_BROKER_SYMBOLS
    assert CFD_BROKER_SYMBOLS == {
        "USTEC": "NASDAQ_CFD",
        "USTECH100M": "NASDAQ_CFD",
        "US30": "US30_CFD",
        "US30M": "US30_CFD",
    }


@pytest.mark.parametrize("symbol", ["ustec", " US30 ", "USTECH100M", "us30m"])
def test_canonical_symbol_lookup_normalises(symbol):
    assert canonical_cfd_symbol(symbol) in {"NASDAQ_CFD", "US30_CFD"}


@pytest.mark.parametrize("symbol", ["NQ", "NASDAQ_CFD", "EURUSD", "", 5])
def test_unsupported_broker_symbols_are_rejected(symbol):
    with pytest.raises(ValueError):
        canonical_cfd_symbol(symbol)


# --------------------------------------------------
# VALIDATION OF MT5 symbol_info()
# --------------------------------------------------

@pytest.mark.parametrize(
    "tick, point, digits",
    [(0.01, 0.01, 2), (0.1, 0.1, 1), (0.25, 0.01, 2), (1.0, 1.0, 0), (0.5, 0.1, 1)],
)
def test_valid_symbol_info_is_known(tick, point, digits):
    spec = validate_cfd_symbol_info("USTEC", info(tick, point, digits))

    assert spec.status == "known"
    assert spec.tick_size == tick
    assert spec.point == point
    assert spec.digits == digits
    assert spec.canonical_symbol == "NASDAQ_CFD"
    assert spec.trade_mode_name == "full"
    assert spec.reason is None


@pytest.mark.parametrize(
    "overrides, reason_fragment",
    [
        ({"tick": None}, "trade_tick_size"),
        ({"tick": 0}, "trade_tick_size"),
        ({"tick": -0.01}, "trade_tick_size"),
        ({"tick": float("nan")}, "trade_tick_size"),
        ({"tick": float("inf")}, "trade_tick_size"),
        ({"tick": True}, "trade_tick_size"),
        ({"point": None}, "point"),
        ({"point": 0}, "point"),
        ({"point": float("nan")}, "point"),
        ({"digits": None}, "digits"),
        ({"digits": -1}, "digits"),
        ({"digits": 2.0}, "digits"),
        ({"point": 0.1, "digits": 2}, "does not match digits"),
        ({"tick": 0.015, "point": 0.01}, "whole multiple"),
        ({"tick": 0.005, "point": 0.01}, "whole multiple"),
    ],
)
def test_invalid_symbol_info_is_unknown(overrides, reason_fragment):
    values = {"tick": 0.01, "point": 0.01, "digits": 2}
    values.update(overrides)

    spec = validate_cfd_symbol_info(
        "US30", info(values["tick"], values["point"], values["digits"])
    )

    assert spec.status == "unknown"
    assert reason_fragment in spec.reason
    assert spec.tick_size is None
    assert spec.point is None


def test_missing_symbol_info_is_unknown():
    spec = validate_cfd_symbol_info("USTEC", None)

    assert spec.status == "unknown"
    assert "no data" in spec.reason
    assert spec.tick_size is None


def test_missing_attributes_are_unknown():
    spec = validate_cfd_symbol_info("USTEC", SimpleNamespace())

    assert spec.status == "unknown"


def test_unrecognised_trade_mode_does_not_invent_a_name():
    spec = validate_cfd_symbol_info("USTEC", info(trade_mode=99))

    assert spec.status == "known"
    assert spec.trade_mode is None
    assert spec.trade_mode_name is None


@pytest.mark.parametrize(
    "mode, name",
    [(0, "disabled"), (1, "long_only"), (2, "short_only"), (3, "close_only"), (4, "full")],
)
def test_trade_mode_names(mode, name):
    assert validate_cfd_symbol_info("USTEC", info(trade_mode=mode)).trade_mode_name == name


# --------------------------------------------------
# REGISTRY
# --------------------------------------------------

def test_registry_reports_unknown_until_read():
    registry = CfdSpecRegistry()

    spec = registry.get("USTEC")

    assert spec.status == "unknown"
    assert spec.tick_size is None
    assert "Not read from MT5" in spec.reason


def test_registry_stores_per_broker_symbol():
    registry = CfdSpecRegistry()
    registry.update(validate_cfd_symbol_info("USTEC", info(0.01, 0.01, 2)))
    registry.update(validate_cfd_symbol_info("USTECH100M", info(0.1, 0.1, 1)))

    assert registry.get("USTEC").tick_size == 0.01
    assert registry.get("USTECH100M").tick_size == 0.1
    assert registry.get("US30").status == "unknown"


def test_registry_rejects_unsupported_symbol():
    with pytest.raises(ValueError):
        CfdSpecRegistry().get("NQ")


def test_global_registry_starts_empty_in_tests():
    assert all(
        details["status"] == "unknown"
        for details in cfd_spec_registry.snapshot().values()
    )


# --------------------------------------------------
# ADAPTER (read-only symbol_info)
# --------------------------------------------------

def test_adapter_reads_spec_with_symbol_info():
    adapter = MT5MarketDataAdapter()
    adapter.connected = True

    with patch.object(
        adapter_module.mt5, "symbol_info", return_value=info(0.01, 0.01, 2)
    ) as symbol_info:
        spec = adapter.read_symbol_spec("ustec")

    symbol_info.assert_called_once_with("USTEC")
    assert spec.status == "known"


def test_adapter_spec_unknown_when_symbol_missing():
    adapter = MT5MarketDataAdapter()
    adapter.connected = True

    with patch.object(adapter_module.mt5, "symbol_info", return_value=None):
        assert adapter.read_symbol_spec("US30").status == "unknown"


def test_adapter_spec_requires_connection():
    with pytest.raises(ConnectionError):
        MT5MarketDataAdapter().read_symbol_spec("USTEC")


# --------------------------------------------------
# POLLER REFRESH
# --------------------------------------------------

class SpecFakeAdapter:
    def __init__(self, infos):
        self.connected = False
        self.infos = infos
        self.spec_reads = 0
        self.connect_calls = 0

    def connect(self):
        self.connect_calls += 1
        self.connected = True

    def check_connection(self):
        return self.connected

    def read_symbol_spec(self, symbol):
        self.spec_reads += 1
        return validate_cfd_symbol_info(symbol, self.infos.get(symbol))

    def get_tick(self, symbol):
        return None


def test_poller_reads_specs_after_connect():
    registry = CfdSpecRegistry()
    fake = SpecFakeAdapter({"USTEC": info(0.01, 0.01, 2), "US30": info(1.0, 1.0, 0)})
    poller = MT5MarketDataPoller(adapter=fake, spec_registry=registry)

    poller._poll_cycle()

    assert registry.get("USTEC").tick_size == 0.01
    assert registry.get("US30").tick_size == 1.0


def test_poller_does_not_reread_known_specs_every_cycle():
    registry = CfdSpecRegistry()
    fake = SpecFakeAdapter({"USTEC": info(), "US30": info()})
    poller = MT5MarketDataPoller(adapter=fake, spec_registry=registry)

    poller._poll_cycle()
    reads_after_first = fake.spec_reads
    poller._poll_cycle()
    poller._poll_cycle()

    assert fake.spec_reads == reads_after_first


def test_poller_retries_unknown_specs():
    registry = CfdSpecRegistry()
    fake = SpecFakeAdapter({"USTEC": info()})  # US30 missing
    poller = MT5MarketDataPoller(adapter=fake, spec_registry=registry)

    poller._poll_cycle()
    assert registry.get("US30").status == "unknown"

    fake.infos["US30"] = info(1.0, 1.0, 0)
    poller._poll_cycle()

    assert registry.get("US30").status == "known"


def test_poller_rereads_specs_after_reconnect():
    registry = CfdSpecRegistry()
    fake = SpecFakeAdapter({"USTEC": info(), "US30": info()})
    poller = MT5MarketDataPoller(adapter=fake, spec_registry=registry)

    poller._poll_cycle()
    reads = fake.spec_reads

    fake.connected = False  # terminal dropped
    poller._poll_cycle()

    assert fake.connect_calls == 2
    assert fake.spec_reads == reads + len(MT5MarketDataPoller.SYMBOLS)


def test_spec_read_failure_does_not_stop_polling():
    registry = CfdSpecRegistry()
    fake = SpecFakeAdapter({})

    def broken(symbol):
        raise RuntimeError("terminal glitch")

    fake.read_symbol_spec = broken
    poller = MT5MarketDataPoller(adapter=fake, spec_registry=registry)

    assert poller._poll_cycle() == {"connected": True}
    assert registry.get("USTEC").status == "unknown"

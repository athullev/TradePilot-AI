
import pytest

from services.volume_profile import VolumeProfile


def test_volume_profile_initialization():
    profile = VolumeProfile()

    assert profile.tick_size == 1.0
    assert profile.value_area_percentage == 70.0


def test_invalid_tick_size():
    with pytest.raises(ValueError):
        VolumeProfile(tick_size=0)


def test_invalid_value_area_percentage():
    with pytest.raises(ValueError):
        VolumeProfile(value_area_percentage=0)


def test_add_trade():
    profile = VolumeProfile(tick_size=1.0)

    profile.add_trade(price=21500.0, volume=10)

    assert profile.volume_at_price[21500.0] == 10


def test_price_is_grouped_by_tick_size():
    profile = VolumeProfile(tick_size=1.0)

    profile.add_trade(price=21500.2, volume=10)
    profile.add_trade(price=21500.4, volume=5)

    assert profile.volume_at_price[21500.0] == 15


def test_negative_volume_is_rejected():
    profile = VolumeProfile()

    with pytest.raises(ValueError):
        profile.add_trade(price=21500, volume=-5)


def test_poc_calculation():
    profile = VolumeProfile()

    profile.add_trade(100, 10)
    profile.add_trade(101, 50)
    profile.add_trade(102, 20)

    assert profile.get_poc() == 101


def test_total_volume_calculation():
    profile = VolumeProfile()

    profile.add_trade(100, 10)
    profile.add_trade(101, 20)
    profile.add_trade(102, 30)

    assert profile.get_total_volume() == 60


def test_value_area_calculation():
    profile = VolumeProfile(value_area_percentage=70)

    profile.add_trade(100, 10)
    profile.add_trade(101, 20)
    profile.add_trade(102, 50)
    profile.add_trade(103, 15)
    profile.add_trade(104, 5)

    result = profile.get_value_area()

    assert result["vah"] is not None
    assert result["val"] is not None
    assert result["vah"] >= result["val"]
    assert result["volume"] >= result["target_volume"]


def test_empty_profile():
    profile = VolumeProfile()

    result = profile.get_profile()

    assert result["total_volume"] == 0
    assert result["poc"] is None
    assert result["vah"] is None
    assert result["val"] is None


def test_add_multiple_trades():
    profile = VolumeProfile()

    trades = [
        {"price": 100, "volume": 10},
        {"price": 101, "volume": 20},
        {"price": 102, "volume": 30},
    ]

    profile.add_trades(trades)

    assert profile.get_total_volume() == 60

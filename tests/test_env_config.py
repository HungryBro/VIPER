"""ค่าจาก env ของ deploy (Q257)"""
import pytest

from server.config import env_positive_int


@pytest.mark.parametrize("raw, expected", [
    (None, 4), ("", 4), ("6", 6), (" 2 ", 2), ("0", 4), ("-1", 4), ("2.5", 4), ("six", 4),
])
def test_env_positive_int(monkeypatch, raw, expected):
    monkeypatch.delenv("VIPER_TEST_INT", raising=False)
    if raw is not None:
        monkeypatch.setenv("VIPER_TEST_INT", raw)
    assert env_positive_int("VIPER_TEST_INT", 4) == expected

# verify that validate_call enforces integer bounds and rejects implicit conversions

import pytest

from scripts.validators import NonNegativeInt, PositiveInt, validate_call


@validate_call
def sample(count: PositiveInt, offset: NonNegativeInt = 0, enabled: bool = True) -> tuple:
    return count, offset, enabled


def test_accepts_boundary_values_and_defaults() -> None:
    assert sample(1) == (1, 0, True)
    assert sample(2, offset=1, enabled=False) == (2, 1, False)


@pytest.mark.parametrize("value", [-1, 0, True, 1.5, "1"])
def test_positive_int(value) -> None:
    with pytest.raises(ValueError, match="count"):
        sample(value)


@pytest.mark.parametrize("value", [-1, False, 0.5, "0"])
def test_nonnegative_int(value) -> None:
    with pytest.raises(ValueError, match="offset"):
        sample(1, offset=value)


@pytest.mark.parametrize("value", [0, 1, "true"])
def test_bool(value) -> None:
    with pytest.raises(ValueError, match="enabled"):
        sample(1, enabled=value)

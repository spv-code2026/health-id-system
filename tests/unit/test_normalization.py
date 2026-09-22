from app.contours.research.normalization import normalized_score


def _ns(x):
    return normalized_score(
        x=x, low=60, high=100, lower_scale=20,
        upper_scale=30, valid_min=20, valid_max=250,
    )


def test_within_range_returns_one() -> None:
    assert _ns(72) == 1.0


def test_below_low_linearly_decreasing() -> None:
    assert _ns(50) == 0.5


def test_above_high_linearly_decreasing() -> None:
    assert _ns(115) == 0.5


def test_out_of_valid_returns_none() -> None:
    assert _ns(500) is None
    assert _ns(10) is None


def test_none_input_returns_none() -> None:
    assert _ns(None) is None

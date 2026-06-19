import pytest

from certforge.truth.source_quality import trust_boost, validate_trust_tier


def test_trust_tier_validation_and_boosts():
    assert validate_trust_tier(1) == 1
    assert trust_boost(1) > trust_boost(5)
    with pytest.raises(ValueError):
        validate_trust_tier(6)


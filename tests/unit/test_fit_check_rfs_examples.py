"""Fit-check categories for the RFS worked example (user code IRC)."""
import pytest

from app.api.v1.features.career_profile.services.fit_check_classifier import classify_fit_check


@pytest.mark.parametrize("profession_code,expected", [
    ("ICR", "HIGH"),    # same letters, same dominant
    ("IRE", "MEDIUM"),  # same dominant, different letters
    ("RIC", "MEDIUM"),  # dominant adjacent on the hexagon
    ("EAS", "LOW"),     # dominant opposite
])
def test_rfs_examples_for_user_irc(profession_code, expected):
    assert classify_fit_check("IRC", profession_code)["match_category"] == expected

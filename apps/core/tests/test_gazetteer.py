import pytest

from apps.core.gazetteer import Gazetteer
from apps.core.geo import Coordinate


@pytest.fixture
def gazetteer(tmp_path):
    path = tmp_path / "places.csv"
    path.write_text(
        "name,state,latitude,longitude\n"
        "Chicago,IL,41.83755,-87.68180\n"
        "St. Louis,MO,38.63580,-90.24510\n"
        "DeForest,WI,43.24780,-89.34370\n"
        "Springfield,IL,39.79100,-89.64460\n"
        "Springfield,MO,37.19430,-93.29160\n",
        encoding="utf-8",
    )
    return Gazetteer.from_csv(path)


def test_lookup_returns_coordinates(gazetteer):
    assert gazetteer.lookup("Chicago", "IL") == Coordinate(41.83755, -87.6818)


def test_lookup_ignores_case_and_surrounding_whitespace(gazetteer):
    assert gazetteer.lookup("  chicago   ", "il") == gazetteer.lookup("Chicago", "IL")


def test_lookup_distinguishes_same_city_name_in_different_states(gazetteer):
    assert gazetteer.lookup("Springfield", "IL") != gazetteer.lookup("Springfield", "MO")


@pytest.mark.parametrize("spelling", ["St. Louis", "St Louis", "Saint Louis", "SAINT LOUIS"])
def test_lookup_treats_saint_abbreviations_alike(gazetteer, spelling):
    assert gazetteer.lookup(spelling, "MO") is not None


def test_lookup_ignores_spacing_differences(gazetteer):
    assert gazetteer.lookup("De Forest", "WI") == gazetteer.lookup("DeForest", "WI")


def test_lookup_returns_none_for_unknown_place(gazetteer):
    assert gazetteer.lookup("Atlantis", "IL") is None
    assert gazetteer.lookup("Chicago", "ON") is None


def test_has_state(gazetteer):
    assert gazetteer.has_state("il")
    assert not gazetteer.has_state("ON")


def test_len_counts_places(gazetteer):
    assert len(gazetteer) == 5

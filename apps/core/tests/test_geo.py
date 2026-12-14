import pytest

from apps.core.geo import (
    Coordinate,
    cumulative_miles,
    decode_polyline,
    haversine_miles,
    is_within_usa,
    sample_path,
    thin_path,
)

NEW_YORK = Coordinate(40.7128, -74.0060)
LOS_ANGELES = Coordinate(34.0522, -118.2437)


class TestHaversine:
    def test_known_distance_between_new_york_and_los_angeles(self):
        assert haversine_miles(NEW_YORK, LOS_ANGELES) == pytest.approx(2446, abs=5)

    def test_zero_for_identical_points(self):
        assert haversine_miles(NEW_YORK, NEW_YORK) == 0

    def test_is_symmetric(self):
        assert haversine_miles(NEW_YORK, LOS_ANGELES) == pytest.approx(
            haversine_miles(LOS_ANGELES, NEW_YORK)
        )


class TestDecodePolyline:
    def test_decodes_reference_example(self):
        # Reference example from the Google encoded polyline specification.
        decoded = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")

        assert decoded == [
            Coordinate(38.5, -120.2),
            Coordinate(40.7, -120.95),
            Coordinate(43.252, -126.453),
        ]

    def test_empty_string_decodes_to_empty_path(self):
        assert decode_polyline("") == []

    def test_supports_precision_six(self):
        assert decode_polyline("_izlhA~rlgdF", precision=6) == [Coordinate(38.5, -120.2)]


class TestIsWithinUsa:
    @pytest.mark.parametrize(
        "point",
        [NEW_YORK, LOS_ANGELES, Coordinate(61.2181, -149.9003), Coordinate(21.3069, -157.8583)],
        ids=["new-york", "los-angeles", "anchorage", "honolulu"],
    )
    def test_accepts_points_in_the_usa(self, point):
        assert is_within_usa(point)

    @pytest.mark.parametrize(
        "point",
        [Coordinate(51.5074, -0.1278), Coordinate(0, 0), Coordinate(19.4326, -99.1332)],
        ids=["london", "null-island", "mexico-city"],
    )
    def test_rejects_points_elsewhere(self, point):
        assert not is_within_usa(point)


class TestPathHelpers:
    path = [Coordinate(40.0, -100.0), Coordinate(40.0, -99.9), Coordinate(40.0, -99.0)]

    def test_cumulative_miles_starts_at_zero_and_accumulates(self):
        cumulative = cumulative_miles(self.path)

        assert cumulative[0] == 0
        assert cumulative[1] == pytest.approx(haversine_miles(self.path[0], self.path[1]))
        assert cumulative[2] == pytest.approx(52.9, abs=0.2)

    def test_cumulative_miles_of_empty_path(self):
        assert cumulative_miles([]) == []

    def test_sample_path_emits_evenly_spaced_mile_markers(self):
        cumulative = cumulative_miles(self.path)

        samples = sample_path(self.path, cumulative, spacing_miles=1.0)

        miles = [mile for mile, _ in samples]
        assert miles[0] == 0
        assert miles[-1] == pytest.approx(cumulative[-1])
        assert all(later - earlier <= 1.0 + 1e-9 for earlier, later in zip(miles, miles[1:]))
        assert len(samples) == int(cumulative[-1]) + 2  # 0..52 plus the end point

    def test_sample_path_interpolates_inside_long_segments(self):
        cumulative = cumulative_miles(self.path)

        samples = sample_path(self.path, cumulative, spacing_miles=1.0)

        mile, point = samples[30]
        assert mile == pytest.approx(30.0)
        assert point.latitude == pytest.approx(40.0)
        assert haversine_miles(self.path[0], point) == pytest.approx(30.0, abs=0.05)

    def test_thin_path_drops_close_points_but_keeps_both_ends(self):
        dense = [Coordinate(40.0, -100.0 + step * 0.001) for step in range(1001)]

        thinned = thin_path(dense, cumulative_miles(dense), min_spacing_miles=5.0)

        assert thinned[0] == dense[0]
        assert thinned[-1] == dense[-1]
        assert 10 <= len(thinned) <= 13

    def test_thin_path_keeps_short_paths_intact(self):
        assert thin_path(self.path[:2], cumulative_miles(self.path[:2]), 50.0) == self.path[:2]

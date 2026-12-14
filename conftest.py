import pytest


@pytest.fixture(autouse=True)
def _reset_process_caches():
    """Keep tests independent of the process-level caches."""
    from django.core.cache import cache

    from apps.core.gazetteer import get_gazetteer
    from apps.stations.index import get_station_index

    cache.clear()
    get_station_index.cache_clear()
    yield
    cache.clear()
    get_station_index.cache_clear()
    get_gazetteer.cache_clear()

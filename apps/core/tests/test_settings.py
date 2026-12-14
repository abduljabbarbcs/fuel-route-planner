"""Settings come from the environment (or a .env file) and are safe in production."""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings

PRODUCTION_SECRET = "x9" * 30
PRODUCTION = {
    "DJANGO_DEBUG": "false",
    "DJANGO_SECRET_KEY": PRODUCTION_SECRET,
    "DJANGO_ALLOWED_HOSTS": "api.example.com",
}

# Every tunable, its environment variable, an override, and the expected parsed value.
OVERRIDES = [
    ("VEHICLE_RANGE_MILES", "321.5", 321.5),
    ("VEHICLE_MPG", "7.5", 7.5),
    ("INITIAL_TANK_FRACTION", "0.5", 0.5),
    ("MAX_STATION_DETOUR_MILES", "9", 9.0),
    ("MIN_SAVING_PER_STOP_USD", "1.25", 1.25),
    ("ROUTE_SAMPLE_SPACING_MILES", "2", 2.0),
    ("ROUTE_GEOMETRY_SPACING_MILES", "0.5", 0.5),
    ("OSRM_BASE_URL", "https://osrm.internal", "https://osrm.internal"),
    ("OSRM_PROFILE", "truck", "truck"),
    ("NOMINATIM_BASE_URL", "https://geo.internal", "https://geo.internal"),
    ("GEOCODER_COUNTRY_CODES", "us,pr", "us,pr"),
    ("GEOCODER_FALLBACK_ENABLED", "false", False),
    ("EXTERNAL_API_USER_AGENT", "acme/2.0", "acme/2.0"),
    ("EXTERNAL_API_TIMEOUT_SECONDS", "4", 4.0),
    ("ROUTE_PLAN_CACHE_SECONDS", "60", 60),
    (
        "MAP_TILE_URL",
        "https://tiles.internal/{z}/{x}/{y}.png",
        "https://tiles.internal/{z}/{x}/{y}.png",
    ),
    ("MAP_TILE_ATTRIBUTION", "Acme Maps", "Acme Maps"),
    ("MAP_TILE_MAX_ZOOM", "16", 16),
    ("MAP_STATION_MARKER_MIN_ZOOM", "9", 9),
    ("LEAFLET_BASE_URL", "https://cdn.internal/leaflet", "https://cdn.internal/leaflet"),
    ("LEAFLET_CSS_INTEGRITY", "sha384-css", "sha384-css"),
    ("LEAFLET_JS_INTEGRITY", "sha384-js", "sha384-js"),
    ("TIME_ZONE", "America/Chicago", "America/Chicago"),
    ("SECURE_REFERRER_POLICY", "no-referrer", "no-referrer"),
    ("SECURE_HSTS_SECONDS", "600", 600),
    ("SECURE_SSL_REDIRECT", "true", True),
]


def load_settings(*names, env=None):
    """Import ``config.settings`` in a fresh interpreter and return the named values."""
    code = (
        "import json, sys, config.settings as s;"
        "print(json.dumps({n: getattr(s, n) for n in sys.argv[1:]}, default=str))"
    )
    inherited = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG"}}
    process_env = {**inherited, "DJANGO_ENV_FILE": os.devnull, **(env or {})}
    result = subprocess.run(
        [sys.executable, "-c", code, *names],
        cwd=settings.BASE_DIR,
        env=process_env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


class TestEnvironmentOverrides:
    def test_every_tunable_can_be_set_from_the_environment(self):
        loaded = load_settings(
            *(name for name, _, _ in OVERRIDES), env={name: raw for name, raw, _ in OVERRIDES}
        )

        assert loaded == {name: expected for name, _, expected in OVERRIDES}

    def test_data_file_and_database_locations_are_configurable(self, tmp_path):
        loaded = load_settings(
            "FUEL_PRICES_CSV",
            "GAZETTEER_PATH",
            "DATABASES",
            env={
                "FUEL_PRICES_CSV": str(tmp_path / "fuel.csv"),
                "GAZETTEER_PATH": str(tmp_path / "places.csv"),
                "DATABASE_PATH": str(tmp_path / "app.sqlite3"),
            },
        )

        assert loaded["FUEL_PRICES_CSV"] == str(tmp_path / "fuel.csv")
        assert loaded["GAZETTEER_PATH"] == str(tmp_path / "places.csv")
        assert loaded["DATABASES"]["default"]["NAME"] == str(tmp_path / "app.sqlite3")

    def test_throttle_rate_is_configurable(self):
        loaded = load_settings("REST_FRAMEWORK", env={"API_THROTTLE_RATE": "5/min"})

        assert loaded["REST_FRAMEWORK"]["DEFAULT_THROTTLE_RATES"] == {"anon": "5/min"}

    def test_content_security_policy_follows_the_configured_map_hosts(self):
        loaded = load_settings(
            "SECURE_CSP",
            env={
                "MAP_TILE_URL": "https://{s}.tiles.internal/{z}/{x}/{y}.png",
                "LEAFLET_BASE_URL": "https://cdn.internal/leaflet@2",
            },
        )

        csp = loaded["SECURE_CSP"]
        assert "https://cdn.internal" in csp["script-src"]
        assert "https://cdn.internal" in csp["style-src"]
        assert "https://*.tiles.internal" in csp["img-src"]
        assert not any("openstreetmap" in src or "unpkg" in src for src in str(csp).split())


class TestDotEnvFile:
    def test_values_are_read_from_the_env_file(self, tmp_path):
        env_file = tmp_path / "custom.env"
        env_file.write_text("VEHICLE_RANGE_MILES=250\nOSRM_PROFILE=truck\n", encoding="utf-8")

        loaded = load_settings(
            "VEHICLE_RANGE_MILES", "OSRM_PROFILE", env={"DJANGO_ENV_FILE": str(env_file)}
        )

        assert loaded == {"VEHICLE_RANGE_MILES": 250.0, "OSRM_PROFILE": "truck"}

    def test_the_example_file_is_valid_and_matches_the_built_in_defaults(self):
        names = [name for name, _, _ in OVERRIDES if not name.startswith("SECURE_")]
        names += ["FUEL_PRICES_CSV", "GAZETTEER_PATH", "DATABASES", "SECURE_CSP", "DEBUG"]

        from_example = load_settings(
            *names, env={"DJANGO_ENV_FILE": str(settings.BASE_DIR / ".env.example")}
        )

        assert from_example == load_settings(*names)

    def test_relative_paths_are_resolved_against_the_project_root(self):
        loaded = load_settings("FUEL_PRICES_CSV", env={"FUEL_PRICES_CSV": "data/other.csv"})

        assert loaded["FUEL_PRICES_CSV"] == str(settings.BASE_DIR / "data" / "other.csv")

    def test_real_environment_variables_win_over_the_env_file(self, tmp_path):
        env_file = tmp_path / "custom.env"
        env_file.write_text("VEHICLE_RANGE_MILES=250\n", encoding="utf-8")

        loaded = load_settings(
            "VEHICLE_RANGE_MILES",
            env={"DJANGO_ENV_FILE": str(env_file), "VEHICLE_RANGE_MILES": "400"},
        )

        assert loaded == {"VEHICLE_RANGE_MILES": 400.0}


class TestProductionSafety:
    def test_development_defaults_need_no_configuration(self):
        loaded = load_settings("DEBUG", "SECURE_SSL_REDIRECT", "SECURE_HSTS_SECONDS")

        assert loaded == {"DEBUG": True, "SECURE_SSL_REDIRECT": False, "SECURE_HSTS_SECONDS": 0}

    def test_production_requires_an_explicit_secret_key(self):
        env = {k: v for k, v in PRODUCTION.items() if k != "DJANGO_SECRET_KEY"}

        with pytest.raises(RuntimeError, match="DJANGO_SECRET_KEY"):
            load_settings("DEBUG", env=env)

    def test_production_requires_allowed_hosts(self):
        with pytest.raises(RuntimeError, match="DJANGO_ALLOWED_HOSTS"):
            load_settings("DEBUG", env={**PRODUCTION, "DJANGO_ALLOWED_HOSTS": ""})

    def test_production_enables_https_hardening_by_default(self):
        loaded = load_settings(
            "DEBUG",
            "SECURE_SSL_REDIRECT",
            "SECURE_HSTS_SECONDS",
            "CSRF_COOKIE_SECURE",
            "ALLOWED_HOSTS",
            env=PRODUCTION,
        )

        assert loaded == {
            "DEBUG": False,
            "SECURE_SSL_REDIRECT": True,
            "SECURE_HSTS_SECONDS": 31536000,
            "CSRF_COOKIE_SECURE": True,
            "ALLOWED_HOSTS": ["api.example.com"],
        }

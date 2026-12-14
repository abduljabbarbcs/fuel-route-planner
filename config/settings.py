"""Project settings.

Every tunable is read from the environment. For local development the variables can be
put in a ``.env`` file in the project root (see ``.env.example``); real environment
variables always take precedence over that file.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(os.environ.get("DJANGO_ENV_FILE", BASE_DIR / ".env"), override=False)


def env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool) -> bool:
    return env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_path(name: str, default: Path) -> Path:
    """A filesystem path; relative values are resolved against the project root."""
    path = Path(env(name, str(default)))
    return path if path.is_absolute() else BASE_DIR / path


def origin_of(url: str) -> str:
    """``scheme://host`` of a URL, for use as a Content Security Policy source."""
    parts = urlsplit(url.replace("{s}", "*"))  # "{s}" is Leaflet's tile sub-domain marker
    return f"{parts.scheme}://{parts.netloc}"


# --- Django -----------------------------------------------------------------
_DEV_SECRET_KEY = "django-insecure-local-development-only"

DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = env("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
ALLOWED_HOSTS = [
    host.strip() for host in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if host
]

# Fail fast instead of running in production with development defaults.
if not DEBUG:
    if SECRET_KEY == _DEV_SECRET_KEY:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DJANGO_DEBUG is false.")
    if not ALLOWED_HOSTS:
        raise ImproperlyConfigured("Set DJANGO_ALLOWED_HOSTS when DJANGO_DEBUG is false.")

INSTALLED_APPS = [
    "rest_framework",
    "apps.stations",
    "apps.routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.csp"]},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env_path("DATABASE_PATH", BASE_DIR / "db.sqlite3"),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Per-process memory cache by default; set REDIS_URL to share the cache between workers
# (requires the "redis" package).
if redis_url := env("REDIS_URL", ""):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": redis_url,
            "KEY_PREFIX": "fuel-route-planner",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "fuel-route-planner",
        }
    }

LANGUAGE_CODE = env("LANGUAGE_CODE", "en-us")
TIME_ZONE = env("TIME_ZONE", "UTC")
USE_TZ = True

# --- Security -------------------------------------------------------------------
# HTTPS hardening is on by default in production and off for local development.
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", not DEBUG)
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0" if DEBUG else "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", not DEBUG)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", not DEBUG)
if env_bool("DJANGO_BEHIND_HTTPS_PROXY", False):
    # Only enable when a trusted proxy sets (and strips client copies of) this header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", not DEBUG)
X_FRAME_OPTIONS = env("X_FRAME_OPTIONS", "DENY")
# Django's default ("same-origin") sends no Referer to other sites, and OpenStreetMap's
# tile servers block such requests. This sends only the origin (never the path or query).
SECURE_REFERRER_POLICY = env("SECURE_REFERRER_POLICY", "strict-origin-when-cross-origin")

# --- Interactive map ---------------------------------------------------------------
MAP_TILE_URL = env("MAP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
MAP_TILE_ATTRIBUTION = env("MAP_TILE_ATTRIBUTION", "&copy; OpenStreetMap contributors")
MAP_TILE_MAX_ZOOM = int(env("MAP_TILE_MAX_ZOOM", "18"))
# Zoom level from which each stop's approximate station position is also drawn.
MAP_STATION_MARKER_MIN_ZOOM = int(env("MAP_STATION_MARKER_MIN_ZOOM", "11"))
# Where leaflet.js / leaflet.css are served from. The integrity hashes pin the exact
# files, so change them together with the URL (leave blank to disable the check).
LEAFLET_BASE_URL = env("LEAFLET_BASE_URL", "https://unpkg.com/leaflet@1.9.4/dist").rstrip("/")
LEAFLET_CSS_INTEGRITY = env(
    "LEAFLET_CSS_INTEGRITY",
    "sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H",
)
LEAFLET_JS_INTEGRITY = env(
    "LEAFLET_JS_INTEGRITY",
    "sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH",
)

# Content Security Policy (built into Django since 6.0). Nothing is allowed by default;
# the map page's inline script/style carry a per-response nonce, and Leaflet is loaded
# with subresource-integrity hashes. The allowed hosts follow the map settings above.
_LEAFLET_ORIGIN = origin_of(LEAFLET_BASE_URL)
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.NONCE, _LEAFLET_ORIGIN],
    "style-src": [CSP.NONCE, _LEAFLET_ORIGIN],
    "img-src": [CSP.SELF, "data:", origin_of(MAP_TILE_URL), _LEAFLET_ORIGIN],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
}

# --- Logging ---------------------------------------------------------------------
_LOG_FORMAT = "{asctime} {levelname} {name}: {message}"
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": env("LOG_FORMAT", _LOG_FORMAT), "style": "{"},
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "apps": {"level": env("LOG_LEVEL", "INFO")},
    },
}

# --- Django REST framework ----------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env("API_THROTTLE_RATE", "120/min")},
    "EXCEPTION_HANDLER": "apps.routing.api.exception_handler.api_exception_handler",
}

# --- Data files -----------------------------------------------------------------
FUEL_PRICES_CSV = env_path("FUEL_PRICES_CSV", DATA_DIR / "fuel-prices-for-be-assessment.csv")
GAZETTEER_PATH = env_path("GAZETTEER_PATH", DATA_DIR / "us_places.csv")

# --- Vehicle assumptions ----------------------------------------------------------
VEHICLE_RANGE_MILES = float(env("VEHICLE_RANGE_MILES", "500"))
VEHICLE_MPG = float(env("VEHICLE_MPG", "10"))
# Share of the tank that is full when the trip starts (1.0 = full, 0.0 = empty).
INITIAL_TANK_FRACTION = float(env("INITIAL_TANK_FRACTION", "1.0"))
# Stations are located by city, so "on the route" means within this many miles of it.
MAX_STATION_DETOUR_MILES = float(env("MAX_STATION_DETOUR_MILES", "5"))
# 0 (default) returns the strict minimum-cost plan, however many stops that takes.
# A positive value skips any stop that would save less than that many dollars.
MIN_SAVING_PER_STOP_USD = float(env("MIN_SAVING_PER_STOP_USD", "0"))
# How finely the route is scanned for nearby stations, and how dense the returned
# route geometry is. Smaller values are more precise and slightly slower/larger.
ROUTE_SAMPLE_SPACING_MILES = float(env("ROUTE_SAMPLE_SPACING_MILES", "1.0"))
ROUTE_GEOMETRY_SPACING_MILES = float(env("ROUTE_GEOMETRY_SPACING_MILES", "0.25"))

# --- External services --------------------------------------------------------------
OSRM_BASE_URL = env("OSRM_BASE_URL", "https://router.project-osrm.org")
OSRM_PROFILE = env("OSRM_PROFILE", "driving")
NOMINATIM_BASE_URL = env("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")
GEOCODER_COUNTRY_CODES = env("GEOCODER_COUNTRY_CODES", "us")
GEOCODER_FALLBACK_ENABLED = env_bool("GEOCODER_FALLBACK_ENABLED", True)
EXTERNAL_API_USER_AGENT = env("EXTERNAL_API_USER_AGENT", "fuel-route-planner/1.0")
EXTERNAL_API_TIMEOUT_SECONDS = float(env("EXTERNAL_API_TIMEOUT_SECONDS", "15"))
ROUTE_PLAN_CACHE_SECONDS = int(env("ROUTE_PLAN_CACHE_SECONDS", "3600"))

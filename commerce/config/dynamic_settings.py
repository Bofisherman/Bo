"""Public dynamic development shop; cart only, no customer registration or payments."""
import os
os.environ["DJANGO_DEBUG"] = "0"
from .settings import *  # noqa: F403,E402

if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise RuntimeError("Dynamic hosting requires a persistent PostgreSQL database.")
DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = "require"
DATABASES["default"]["CONN_MAX_AGE"] = 0
host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "")
if host and host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(host)
if host:
    CSRF_TRUSTED_ORIGINS.append("https://" + host)
ROOT_URLCONF = "config.dynamic_urls"
BOZ_BRAND_PREVIEW = False
BOZ_DYNAMIC_PREVIEW = True
SHOP_DEMO_PAYMENTS = False
SHOP_REGISTRATION_ENABLED = False
STRIPE_SECRET_KEY = ""
STRIPE_WEBHOOK_SECRET = ""
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
STORAGES["default"] = {"BACKEND": "shop.cloud_media.DatabasePhotoStorage"}

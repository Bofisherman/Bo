"""Isolated settings for generating public static previews, never for serving Django."""
import os

# These settings must never read credentials or customer data.
os.environ["DJANGO_DEBUG"] = "1"
os.environ.pop("SHOP_DATABASE_URL", None)
os.environ.pop("SHOP_STRIPE_SECRET_KEY", None)
os.environ.pop("SHOP_STRIPE_WEBHOOK_SECRET", None)
os.environ.pop("BOZ_SMTP_HOST", None)
from .settings import *  # noqa: E402,F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
SECRET_KEY = "static-preview-export-only-not-a-server"
ALLOWED_HOSTS = ["testserver"]
BOZ_BRAND_PREVIEW = True
SHOP_DEMO_PAYMENTS = False
SHOP_REGISTRATION_ENABLED = False
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
ROOT_URLCONF = "config.preview_urls"

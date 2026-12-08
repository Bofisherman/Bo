import os
from pathlib import Path
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY is required outside development")
    SECRET_KEY = "local-development-only-not-for-production"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
CSRF_TRUSTED_ORIGINS = [x for x in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if x]
INSTALLED_APPS = [
    "shop.admin_site.BozAdminConfig", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "shop",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True, "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages", "shop.context.cart_count",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
# Never reuse the old application's DATABASE_URL implicitly.
DB_URL = os.getenv("SHOP_DATABASE_URL")
if not DEBUG and not DB_URL:
    raise RuntimeError("Set SHOP_DATABASE_URL to a separate shop database")
DATABASES = {"default": dj_database_url.parse(DB_URL, conn_max_age=60) if DB_URL else {
    "ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
}}
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + x} for x in (
        "UserAttributeSimilarityValidator", "MinimumLengthValidator",
        "CommonPasswordValidator", "NumericPasswordValidator")
]
AUTHENTICATION_BACKENDS = ["shop.authentication.VerifiedEmailBackend"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "account"
LOGOUT_REDIRECT_URL = "home"
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.getenv("SHOP_MEDIA_ROOT", str(BASE_DIR / "media")))
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_HSTS_SECONDS = 3600 if not DEBUG else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
STRIPE_SECRET_KEY = os.getenv("SHOP_STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("SHOP_STRIPE_WEBHOOK_SECRET", "")
SHOP_DEMO_PAYMENTS = DEBUG and os.getenv("SHOP_DEMO_PAYMENTS", "1") == "1"
# Live payment mode intentionally disabled for this development release.
if STRIPE_SECRET_KEY and not STRIPE_SECRET_KEY.startswith("sk_test_"):
    raise RuntimeError("Only Stripe test keys are accepted in this development release")
SHOP_ORIGIN = os.getenv("SHOP_ORIGIN", "http://localhost:8000").rstrip("/")

# Email verification: local console is a deliberate development-only mailbox.
EMAIL_HOST = os.getenv("BOZ_SMTP_HOST", "")
EMAIL_PORT = int(os.getenv("BOZ_SMTP_PORT", "587"))
EMAIL_HOST_USER = os.getenv("BOZ_SMTP_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("BOZ_SMTP_PASSWORD", "")
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv("BOZ_FROM_EMAIL", "boz@example.invalid")
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST or not DEBUG
                 else "django.core.mail.backends.console.EmailBackend")
SHOP_REGISTRATION_ENABLED = DEBUG or (
    os.getenv("BOZ_REGISTRATION_ENABLED") == "1"
    and bool(EMAIL_HOST and os.getenv("BOZ_FROM_EMAIL"))
    and SHOP_ORIGIN.startswith("https://")
)

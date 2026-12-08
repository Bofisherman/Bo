#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=config.dynamic_settings
python manage.py migrate --noinput
python manage.py init_cloud_admin
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 4 --timeout 90

#!/usr/bin/env bash
set -euo pipefail
pip install -r requirements.txt
DJANGO_SETTINGS_MODULE=config.dynamic_settings python manage.py collectstatic --noinput

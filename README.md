# BOZ — Born to cast

BOZ is a standalone Django storefront. The application lives in `commerce/`.
The original Flask course website remains on the `main` branch; this
development branch contains only the new storefront. Existing legacy user
accounts, databases and production services have not been migrated or modified.

## Local development

```bash
cd commerce
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Existing developers only need to pull updates, activate the existing
`.venv`, and run migrations. See [commerce/README.md](commerce/README.md)
for admin, tests, images and isolated staging setup. No real payments.

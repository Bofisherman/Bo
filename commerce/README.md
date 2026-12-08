# Boz 2.0 — development shop

The independent Django application lives in `commerce/`. The legacy Flask course site remains on the `main` branch and is no longer included in this development branch. Do not connect the new shop to its database or deploy this branch to the existing live service.

## Run locally (macOS / Linux)

From the commerce directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/ and http://127.0.0.1:8000/admin/. Use invented customer details. The seeded product names, artwork, prices, stock and Germany-only shipping rate are fictional. Demo checkout changes the database but charges nothing. The seed command will not overwrite existing stock.

## Test

```bash
python manage.py test
python manage.py makemigrations --check --dry-run
python manage.py check
```

## Separate Render staging site

Do not modify the existing Render service; create a new PostgreSQL database and new Python web service. No real customer data in staging.

| Setting | Value |
|---|---|
| Branch | v2-ecommerce |
| Root directory | commerce |
| Build | pip install -r requirements.txt && python manage.py collectstatic --noinput |
| Pre-deploy (paid service) | python manage.py migrate --noinput |
| Start | python -m gunicorn config.wsgi:application --bind 0.0.0.0:$PORT |
| DJANGO_DEBUG | 0 |
| DJANGO_SECRET_KEY | generated secret |
| SHOP_DATABASE_URL | new PostgreSQL internal URL, not legacy URL |
| DJANGO_ALLOWED_HOSTS | exact new staging hostname |
| DJANGO_CSRF_TRUSTED_ORIGINS | https://new-staging-hostname |
| SHOP_ORIGIN | same https origin |
| SHOP_DEMO_PAYMENTS | 0 |

Create an administrator via Render Shell and create fictional products in Admin. Stage access should be restricted to testers; this code does not implement an access gate for the public storefront. Do not connect custom domain yet. Render reference: https://render.com/docs/deploy-django and https://render.com/docs/deploys.

## Stripe TEST mode only

Supply both SHOP_STRIPE_SECRET_KEY (sk_test_...) and SHOP_STRIPE_WEBHOOK_SECRET to enable hosted Checkout. Register the webhook at /payments/webhook/ for checkout.session.completed and checkout.session.expired, using a Stripe test account. Configure SHOP_ORIGIN for the actual staging URL. Do not commit keys. No live keys accepted. Confirmation comes from a signed webhook, never success redirect. An expired Checkout session releases its reservation. If session creation times out, order remains pending and requires manual reconciliation before restoring stock; do not release stock until Stripe confirms no payment is possible. Webhook delivery and Stripe account integration must still be tested with test credentials. No actual payment was performed.

## Before commercial launch

- Rotate potentially exposed legacy SMTP credentials, revoke exposed SSH key, audit Git history and logs, make a private repository or sanitize history with a coordinated plan. Do not copy legacy credentials to the new service.
- Confirm real product names, photos, prices, VAT, shipping costs, payment options, stock and packing process. German/EU legal requirements must be reviewed, including privacy, legal notice, withdrawal, product safety and tax handling. 
- Real payment activation requires separate review, Stripe test end-to-end, refunds/cancellations, invoice and fulfilment workflows, webhook reconciliation, idempotency and concurrency testing on PostgreSQL.
- Add order notification email, account email verification, password reset, backups and restore drill, rate limiting, monitoring, automated deployment pipeline and staging access restriction.
- No user migration performed. No changes deployed to the existing domain.

## Brand preview / photography
The homepage currently uses three existing images from the legacy repository
(`home1.jpg`, `register2.jpg`, `home.jpg`) as temporary editorial photography.
Confirm ownership/licensing before commercial release; replace via the files in
`static/shop/photography/`. No new synthetic human imagery was added.
Product concept illustrations are labelled as such.

After pulling the visual update, run `pip install -r requirements.txt` and
`python manage.py migrate`. In Admin → Products, upload your own JPG, PNG or
WebP under Photo; it takes precedence over Image URL. Files are stored locally
in `commerce/media/` (not tracked by Git). Use only photos you own or have
permission to use. Before staging/production, configure durable media storage
and media serving; Django only serves uploaded files in DEBUG mode.

## BOZ customer accounts
The new Django shop has its own login, registration, password change, POST logout,
customer dashboard and account-linked order history. Guest checkout remains
available. Only the authenticated order owner can open an account order receipt;
guest receipts retain the existing session-only access rule. No old Flask
accounts or passwords were imported. Email verification, password reset,
Google/Apple sign-in and login rate limiting are not configured yet; address
these before public account registration. Use fictitious data locally.

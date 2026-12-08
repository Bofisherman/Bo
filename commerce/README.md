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
- Add order notification email, password reset, backups and restore drill, rate limiting, monitoring, automated deployment pipeline and staging access restriction.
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
accounts or passwords were imported. Customer email verification is required;
old unverified customer accounts are blocked without deleting accounts or orders.
Staff accounts created by the administrator are exempt. Password reset,
Google/Apple sign-in, registration abuse protection and login rate limiting
remain outstanding before public release. Use fictitious data locally.

### Verify email before creating a customer account

Registration requests an email address only. Its owner must open the one-time
link and choose their username and password; the account does not exist before
that step. Only a SHA-256 token digest is stored, links expire after 30 minutes,
and a two-minute per-address resend cooldown prevents rapid duplicate messages.
An email address can belong to only one verified customer. Old unverified
customer accounts and their orders are retained but cannot log in. Do not
automatically attach an old account or its orders merely by matching its email.

Local development defaults to the Django console email backend. The verification
message appears in the runserver terminal; this simulates mail delivery and does
not prove mailbox ownership. Use fake addresses only in this mode.

To test actual inbox delivery, configure your own SMTP service in the shell or
Render secret environment settings (never commit its credentials):

- BOZ_SMTP_HOST: your SMTP provider's server
- BOZ_SMTP_PORT: defaults to 587 (TLS)
- BOZ_SMTP_USER: provider username
- BOZ_SMTP_PASSWORD: provider credential
- BOZ_FROM_EMAIL: authorized sender address
- SHOP_ORIGIN: externally accessible HTTPS storefront origin in production
- BOZ_REGISTRATION_ENABLED=1: explicitly enable public registration after
  real delivery and security review. With DEBUG off, registration remains
  disabled unless the mail host, sender and HTTPS origin are set.

No external email provider has been connected or tested in this implementation.
Before public release, configure abuse throttling across workers, sanitize access
logs to avoid retaining verification URLs, use HTTPS, and test deliverability.

## Free public brand preview (no commerce or customer data)

The public preview is a **static export**, not a running Django application.
It uses the same storefront templates and brand assets as the local shop, but
builds from a fresh in-memory database containing only fictional concepts.
There are no customer accounts, purchase forms, stock counts, prices, admin,
payment handlers, uploaded media, or live database connections in the export.
The collection's category filters and search run entirely in the browser.

From `commerce/` (with your virtual environment activated):

```bash
python -m pip install -r requirements.txt
python build_preview.py
python -m http.server 8080 --directory preview_dist --bind 127.0.0.1
```

Open http://127.0.0.1:8080/. The generated folder is ignored by Git and replaced
each time you run the build. Keep using `python manage.py runserver` on port
8000 for the full local development shop. Never run a Django web server with
the export-only `config.preview_settings` module.

### Render static preview (separate service)

Create **New → Static Site**, not Web Service. Keep the existing live Flask
service, database and DNS untouched until the new preview is reviewed.

| Setting | Value |
|---|---|
| Name | boz-brand-preview |
| Repository | Bofisherman/Bo |
| Branch | v2-ecommerce |
| Root Directory | commerce |
| Build Command | python -m pip install -r requirements.txt && python build_preview.py |
| Publish Directory | preview_dist |

Do not copy any production environment variables, database URLs, SMTP keys
or Stripe keys into this static service. No additional database is necessary.
Review the generated onrender.com URL before making any domain changes.
Render's static tier is free within its usage allowances; verify those limits
and that your existing domain quota is sufficient before connecting the domain.
Before making the preview public, confirm image rights and any required legal
notice for the intended audience. Search-engine indexing is discouraged during
development (noindex/robots.txt); these are not access controls.

Once the preview has been reviewed and you explicitly approve the cutover,
connect your existing domain to the static service and update DNS as prescribed
by Render. Keep the legacy service intact until the cutover is verified.
This is not a commercial launch; never collect real orders or customer data here.

## Shopify-ready storefront boundary

The current shop is **local-only**. No Shopify account, billing, credentials,
remote catalog, or real checkout has been connected or enabled.

- `shop/catalog.py` defines the provider protocol and immutable display records
  for listing/detail pages: product handle (slug), category, title, description,
  image, from-price, availability, and variant references/SKUs. Views/templates
  use this contract, not Django ORM objects.
- `LocalCatalog` adapts the existing database. This also serves the isolated
  public static export. Product images, brand assets, type, CSS, and page
  templates remain reusable when a different provider replaces it.
- Future Shopify Storefront API provider: map handles, collections, variants,
  money/currency and availability; support pagination, API error handling,
  caching, and Shopify-hosted product images. Do not treat Shopify IDs as local
  integer primary keys; use opaque provider identifiers.
- Before enabling Shopify purchases, replace the **whole** cart/checkout and
  order flow with Shopify cart operations and its returned checkout URL; never
  send Shopify purchases through local stock reservations or Stripe test code.
  Shopify becomes the source of truth for products, stock, prices and commerce
  orders. Replace or explicitly integrate the account system using the Customer
  Account API; do not automatically link existing accounts merely by email.
- Keep preview export isolated from any real Shopify store. Test with mock or
  development data first, and require an explicit release decision before
  enabling real commerce/billing.

Official integration reference:
https://shopify.dev/docs/storefronts/headless/bring-your-own-stack

## Brand typography

Inter Variable (headlines, UI and body) and Barlow Condensed SemiBold
(technical/section labels) are self-hosted in `static/shop/fonts/`, with their
original SIL Open Font License texts. No third-party font request is required.
Inter source: https://github.com/rsms/inter ; Barlow source:
https://github.com/google/fonts/tree/main/ofl/barlowcondensed .
The BOZ wordmark remains provisional text rather than a finalized brand logo.

## BOZ Studio (local admin)

Run the normal Django development server and visit
http://127.0.0.1:8000/admin/ with a previously created staff/superuser account.
The overview shows permission-scoped product, stock and development-order counts;
click a card for the corresponding filtered records. The public static website
has no admin URL, login endpoint or database. Do not expose the development
server publicly or upload customer details. If Shopify is selected for launch,
Shopify Admin will become the operational source of truth for commercial orders,
inventory and catalog data; the local BOZ Studio is for development.

### Save product and photo together

Open Add product (or click a product name), fill in product information, choose
a JPG, PNG or WebP photo up to 10 MB, add variants as needed, and click Save once.
The product, image reference and variants use the usual Django admin validation
and database transaction. The photo is sent with the form in a single bounded
binary request to avoid the observed browser multipart CSRF failure. Django
still checks the staff permissions and CSRF token. Validation errors leave the
form in place; check the product list before retrying an unconfirmed network
request. The native form remains available without JavaScript.

### Publish a collection to the free static website

The public Render build remains separate from your local Django database.
Saving a product does not publish it. From Studio > Products, click
**Publish to website**, check the products you want to appear in the public
collection, confirm the replacement, then click **Publish to website**.
The local Studio automatically prepares a public snapshot, commits just
`commerce/published_catalog.json`, and pushes it to the existing
Bofisherman/Bo `v2-ecommerce` branch. No manual Git commands for routine
catalog updates. Render updates after a successful auto-deploy. Auto-deploy
must be enabled on the existing static service; otherwise manually deploy.

Requirements: the local server must run on loopback in development mode,
you must be logged in as a superuser, and the Mac must already have GitHub
write access to the repository (using its existing Git credential helper or
SSH key), with a configured Git author identity. The publisher refuses
other remotes, branches, staged files, unrelated unpublished commits, and
diverged history. If GitHub has newer code, update the local clone first;
if login fails, authenticate Git on your Mac and retry. A failed push may
leave a local catalog-only commit; the next attempt can safely retry it.
Other working files and the database are never added to the publish commit.
A successful push is not a confirmation of deployment; check Render.

Only active products with active variants can be published. Unchecked items
stay local. By default eligible items are checked; review the selection.
The snapshot contains public names, slugs, categories, descriptions,
colour/size specs and optimized WebP photos, not customer records,
original image metadata, inventory, SKU, prices or credentials. External
image URLs are not exported; upload an image file. Only publish content
you own or are authorized to use. Historical Git commits can retain
previously published content. Payment and accounts remain disabled on the
public preview.

For an offline release review, the original prepare-only action remains
available in Actions. Run `python build_preview.py` and
`python -m http.server 8080 --directory preview_dist --bind 127.0.0.1`
to inspect before publishing. Without a snapshot, the build uses fictional
demo products. To remove every product, the command-line fallback remains
`python manage.py prepare_catalog --empty`, followed by committing that
snapshot and deploying.

## Optional dynamic development deployment (Render Free + external PostgreSQL)

Keep the existing static site intact until the new service and migrated catalog
are verified. This is a development catalog, not a production ecommerce launch.
Create a **new dedicated** free PostgreSQL database (e.g. Neon Free), not the
legacy Flask DB and not an expiring Render Free database. Keep within the free
quotas; do not enable paid services or upgrades. Photos are re-encoded as WebP
and stored in the database, not Render's ephemeral disk. This is for a small
development catalog only; use object storage for a larger production store.

Create a new Render **Web Service** from Bofisherman/Bo, branch
`v2-ecommerce`, root directory `commerce`, Python runtime, Free instance.
Build command: `bash build_render.sh`. Start command: `bash start_render.sh`.
Health check: `/healthz/`. Environment variables:

- `DJANGO_SECRET_KEY`: unique strong random key (do not commit).
- `SHOP_DATABASE_URL`: dedicated PostgreSQL connection string, with SSL.
- `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`: initial admin
  username and strong unique password. Set as secrets in Render. After the
  first successful deployment remove the password environment variable; the
  existing admin stays intact.
- `DJANGO_ALLOWED_HOSTS`: comma-separated hostnames if using a custom domain.
- `DJANGO_CSRF_TRUSTED_ORIGINS`: matching HTTPS origins, comma-separated.

The onrender.com hostname is automatically allowed. The start script migrates
the database and initializes the first administrator if none exists.
The dynamic settings force DEBUG=False, disable customer accounts and checkout,
and expose only the brand catalog and authenticated Django admin.

Once the new service is live, migrate existing local catalog (once, **before**
adding cloud products). On your Mac, from commerce, using the local SQLite
settings and activated virtualenv:

```sh
python manage.py migrate
python manage.py transfer_catalog
```

Paste the dedicated cloud PostgreSQL URL at the hidden prompt; never send it in
chat or commit it. It copies only products (including drafts), variants and
optimized uploaded photos in a transaction, refusing a destination that
already has products. Accounts, orders, sessions and credentials are not copied.
Keep the original local database/media as a backup.

Open the new onrender.com URL and /admin/, check products and photos, and
verify a save changes the dynamic storefront. Only then move the custom
domain from the static service to the new Web Service; leave the static
service available as rollback. Set the custom host/origin environment values
and follow Render's DNS verification instructions. Routine product changes
use the online admin and no longer require git or a deployment.

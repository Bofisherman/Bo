"""Export only the three public storefront views from a fresh, in-memory database."""
import os
import shutil
from pathlib import Path

os.environ["DJANGO_SETTINGS_MODULE"] = "config.preview_settings"
import django
django.setup()

from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from shop.catalog import get_catalog
from shop.publication import load_catalog, snapshot_path

root = Path(__file__).resolve().parent
output = root / "preview_dist"
# The fixed generated-only directory never contains the local commerce DB.
if output.exists():
    shutil.rmtree(output)
output.mkdir()
call_command("migrate", verbosity=0, interactive=False)
if snapshot_path().exists():
    load_catalog(snapshot_path(), output)
    print("Using explicitly prepared public catalog.")
else:
    call_command("seed_demo")
client = Client()
urls = [reverse("home"), reverse("catalog")]
urls.extend(reverse("detail", args=[product.slug]) for product in get_catalog().list_products())
for url in urls:
    response = client.get(url)
    if response.status_code != 200:
        raise RuntimeError(f"Preview export failed for {url}: {response.status_code}")
    dest = output / url.strip("/") / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(response.content)
# Copy only source storefront assets, not uploads, logs, or database.
shutil.copytree(root / "static" / "shop", output / "static" / "shop")
(output / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
print(f"Built {len(urls)} public pages into {output}")

import stripe
import uuid
from django.db import IntegrityError
from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe
from django.views.decorators.csrf import csrf_exempt
from .models import Variant, Order, StoryCover
from .catalog import get_catalog, SORT_ORDERS
from .forms import CheckoutForm
from .services import cart_lines, totals, reserve_order, settle_order, CartError

def home(request):
    provider = get_catalog()
    return render(request, "shop/home.html", {
        "story_cover_available": not getattr(settings, "BOZ_BRAND_PREVIEW", False) and StoryCover.objects.exists(),
        "products": provider.list_products(limit=4),
        "categories": provider.categories,
        "bestsellers": provider.list_products(collection="bestsellers", limit=4),
        "sale_products": provider.list_products(collection="sale", limit=4),
    })


@require_safe
def story_cover(request):
    cover = get_object_or_404(StoryCover, pk=1)
    response = HttpResponse(bytes(cover.data), content_type="image/webp")
    response["Cache-Control"] = "no-cache"
    return response


def catalog(request):
    provider = get_catalog()
    category = request.GET.get("category", "")
    if category not in dict(provider.categories):
        category = ""
    query = request.GET.get("q", "").strip()[:100]
    sort = request.GET.get("sort", "new")
    if sort not in SORT_ORDERS:
        sort = "new"
    collection = request.GET.get("collection", "")
    if collection not in {"bestsellers", "sale"}:
        collection = ""
    if getattr(settings, "BOZ_BRAND_PREVIEW", False):
        collection = ""
    products = provider.list_products(category=category, query=query, sort=sort, collection=collection)
    return render(request, "shop/catalog.html", {
        "products": products, "category": category, "categories": provider.categories,
        "query": query, "sort": sort, "collection": collection,
    })


def detail(request, slug):
    result = get_catalog().detail(slug)
    if result is None:
        raise Http404("Product not found")
    return render(request, "shop/detail.html", {
        "product": result.product, "variants": result.variants,
        "in_stock": result.product.in_stock,
    })


def cart(request):
    lines = cart_lines(request.session.get("cart", {}))
    subtotal, shipping, total = totals(lines)
    # Remove unavailable products from the browsing bag; never reserve or decrement stock.
    current = {str(line["variant"].pk): line["quantity"] for line in lines}
    if current != request.session.get("cart", {}):
        request.session["cart"] = current
    return render(request, "shop/cart.html", locals())

@require_POST
def add(request):
    try: variant_id = int(request.POST.get("variant", ""))
    except (ValueError, TypeError): return HttpResponseBadRequest("Invalid variant")
    variant = get_object_or_404(Variant, pk=variant_id, active=True, product__active=True)
    try: qty = int(request.POST.get("quantity", "1"))
    except (ValueError, TypeError): return HttpResponseBadRequest("Invalid quantity")
    bag = request.session.get("cart", {})
    new_qty = bag.get(str(variant.pk), 0) + qty
    if not 1 <= qty <= 99 or new_qty > min(99, variant.stock):
        messages.error(request, "That quantity is not available.")
        return redirect("detail", slug=variant.product.slug)
    bag[str(variant.pk)] = new_qty
    request.session["cart"] = bag
    request.session["checkout_token"] = str(uuid.uuid4())
    messages.success(request, "Added to your bag.")
    return redirect("cart")

@require_POST
def update(request, pk):
    bag = request.session.get("cart", {})
    try: qty = int(request.POST.get("quantity", "0"))
    except (ValueError, TypeError): return HttpResponseBadRequest("Invalid quantity")
    if qty == 0:
        bag.pop(str(pk), None)
    else:
        variant = get_object_or_404(Variant, pk=pk, active=True, product__active=True)
        if not 1 <= qty <= min(99, variant.stock):
            messages.error(request, "That quantity is not available.")
            return redirect("cart")
        bag[str(pk)] = qty
    request.session["cart"] = bag
    request.session["checkout_token"] = str(uuid.uuid4())
    return redirect("cart")

@require_safe
def preview_checkout(request):
    lines = cart_lines(request.session.get("cart", {}))
    if not lines:
        return redirect("cart")
    subtotal, shipping, total = totals(lines)
    return render(request, "shop/preview_checkout.html", {
        "lines": lines, "subtotal": subtotal, "shipping": shipping, "total": total,
    })


def checkout(request):
    if getattr(settings, "BOZ_DYNAMIC_PREVIEW", False):
        return preview_checkout(request)
    bag = request.session.get("cart", {})
    if not bag: return redirect("cart")
    lines = cart_lines(bag)
    subtotal, shipping, total = totals(lines)
    available = bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET) or settings.SHOP_DEMO_PAYMENTS
    initial = {"country": "DE"}
    if request.user.is_authenticated:
        initial.update(email=request.user.email, name=request.user.get_full_name())
    form = CheckoutForm(request.POST or None, initial=initial)
    token = request.session.get("checkout_token")
    if not token:
        token = str(uuid.uuid4())
        request.session["checkout_token"] = token
    if request.method == "POST" and form.is_valid() and available:
        method = "stripe" if settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET else "demo"
        try:
            order = reserve_order(bag, form.cleaned_data, method, token, customer=request.user if request.user.is_authenticated else None)
        except IntegrityError:
            messages.error(request, "This checkout was already submitted. Check your existing order.")
            return redirect("cart")
        except CartError as exc:
            messages.error(request, str(exc))
            return redirect("cart")
        request.session["last_order"] = str(order.pk)
        request.session["cart"] = {}
        if method == "demo":
            return redirect("receipt", pk=order.pk)
        try:
            stripe.api_key = settings.STRIPE_SECRET_KEY
            session = stripe.checkout.Session.create(
                mode="payment", payment_method_types=["card"], customer_email=order.email,
                line_items=[{"price_data": {"currency": "eur", "unit_amount": int(item.unit_price*100), "product_data": {"name": item.name}}, "quantity": item.quantity} for item in order.items.all()] + ([{"price_data": {"currency": "eur", "unit_amount": int(order.shipping*100), "product_data": {"name": "Shipping"}}, "quantity": 1}] if order.shipping else []),
                success_url=settings.SHOP_ORIGIN + reverse("receipt", args=[order.pk]),
                cancel_url=settings.SHOP_ORIGIN + reverse("receipt", args=[order.pk]),
                metadata={"order_id": str(order.pk)}, idempotency_key=str(order.pk),
            )
            order.stripe_session = session.id
            order.save(update_fields=["stripe_session"])
            return redirect(session.url)
        except stripe.StripeError:
            # Keep reservation for manual reconciliation: creation may have succeeded remotely.
            messages.error(request, "Test payment could not start. Order reserved for review.")
            return redirect("receipt", pk=order.pk)
    return render(request, "shop/checkout.html", locals())

def receipt(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if order.customer_id is not None:
        allowed = request.user.is_authenticated and request.user.pk == order.customer_id
    else:
        allowed = request.session.get("last_order") == str(pk)
    if not allowed:
        return HttpResponse("Order not found", status=404)
    return render(request, "shop/receipt.html", {"order": order})

@csrf_exempt
@require_POST
def webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET: return HttpResponse(status=503)
    try:
        event = stripe.Webhook.construct_event(request.body, request.headers.get("Stripe-Signature", ""), settings.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponse(status=400)
    if event["type"] not in ("checkout.session.completed", "checkout.session.expired"):
        return HttpResponse(status=200)
    obj = event["data"]["object"]
    paid = event["type"] == "checkout.session.completed"
    if paid and obj["payment_status"] != "paid": return HttpResponse(status=200)
    try:
        settle_order(obj["metadata"]["order_id"], obj["id"], paid, obj.get("amount_total"), obj.get("currency"))
    except (Order.DoesNotExist, CartError, KeyError, ValueError):
        return HttpResponse(status=409)
    return HttpResponse(status=200)

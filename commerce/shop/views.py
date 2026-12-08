import stripe
import uuid
from django.db import IntegrityError
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Min, Q, Exists, OuterRef
from .models import Product, Variant, Order
from .forms import CheckoutForm
from .services import cart_lines, totals, reserve_order, settle_order, CartError

def home(request):
    return render(request, "shop/home.html", {"products": products_qs()[:3]})

def products_qs():
    return Product.objects.filter(active=True, variants__active=True).annotate(
        from_price=Min("variants__price", filter=Q(variants__active=True)),
        in_stock=Exists(Variant.objects.filter(product_id=OuterRef("pk"), active=True, stock__gt=0)),
    ).order_by("-created", "pk")

def catalog(request):
    products = products_qs()
    category = request.GET.get("category", "")
    if category in Product.Category.values:
        products = products.filter(category=category)
    else:
        category = ""
    query = request.GET.get("q", "").strip()[:100]
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
    sort = request.GET.get("sort", "new")
    orders = {"new": ("-created", "pk"), "price-asc": ("from_price", "pk"), "price-desc": ("-from_price", "pk")}
    if sort not in orders:
        sort = "new"
    products = products.order_by(*orders[sort])
    return render(request, "shop/catalog.html", {"products": products, "category": category, "categories": Product.Category.choices, "query": query, "sort": sort})

def detail(request, slug):
    product = get_object_or_404(Product, slug=slug, active=True)
    variants = product.variants.filter(active=True).order_by("price", "sku")
    return render(request, "shop/detail.html", {"product": product, "variants": variants, "in_stock": variants.filter(stock__gt=0).exists()})

def cart(request):
    lines = cart_lines(request.session.get("cart", {}))
    subtotal, shipping, total = totals(lines)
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

def checkout(request):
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

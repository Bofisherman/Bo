from decimal import Decimal
from django.db import transaction
from django.db.models import F
from .models import Variant, Order, OrderItem

class CartError(Exception): pass

def cart_lines(cart):
    variants = Variant.objects.filter(pk__in=cart, active=True, product__active=True).select_related("product")
    return [{"variant": v, "quantity": cart[str(v.pk)], "total": v.price * cart[str(v.pk)]} for v in variants]

def totals(lines):
    subtotal = sum((line["total"] for line in lines), Decimal("0"))
    shipping = Decimal("0") if subtotal >= 50 or not lines else Decimal("4.90")
    return subtotal, shipping, subtotal + shipping

@transaction.atomic
def reserve_order(cart, details, method, checkout_token=None, customer=None):
    if not cart:
        raise CartError("Your bag is empty.")
    variants = list(Variant.objects.select_for_update().filter(pk__in=cart, active=True, product__active=True).select_related("product").order_by("pk"))
    if len(variants) != len(cart):
        raise CartError("A product in your bag is no longer available.")
    lines = []
    for variant in variants:
        qty = cart[str(variant.pk)]
        if not isinstance(qty, int) or not 1 <= qty <= 99:
            raise CartError("Invalid quantity.")
        if not Variant.objects.filter(pk=variant.pk, stock__gte=qty).update(stock=F("stock")-qty):
            raise CartError(f"Not enough stock for {variant.product.name}.")
        lines.append({"variant": variant, "quantity": qty, "total": variant.price * qty})
    subtotal, shipping, total = totals(lines)
    order = Order.objects.create(customer=customer, **details, **({"checkout_token": checkout_token} if checkout_token else {}), subtotal=subtotal, shipping=shipping, total=total, payment_method=method, status=Order.Status.PAID if method == "demo" else Order.Status.PENDING)
    OrderItem.objects.bulk_create([OrderItem(order=order, variant=line["variant"], name=str(line["variant"]), sku=line["variant"].sku, unit_price=line["variant"].price, quantity=line["quantity"]) for line in lines])
    return order

@transaction.atomic
def settle_order(order_id, session_id, paid, amount=None, currency=None):
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.payment_method != "stripe" or order.stripe_session != session_id:
        raise CartError("Payment session does not match order.")
    if paid and (amount != int(order.total*100) or currency != "eur"):
        raise CartError("Payment amount does not match order.")
    if order.status != Order.Status.PENDING:
        return
    if paid:
        order.status = Order.Status.PAID
    else:
        for item in order.items.all():
            Variant.objects.filter(pk=item.variant_id).update(stock=F("stock")+item.quantity)
        order.status = Order.Status.CANCELLED
    order.save(update_fields=["status"])

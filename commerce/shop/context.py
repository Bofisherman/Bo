from django.conf import settings

def cart_count(request):
    return {"cart_count": sum(request.session.get("cart", {}).values()),
            "brand_preview": getattr(settings, "BOZ_BRAND_PREVIEW", False)}

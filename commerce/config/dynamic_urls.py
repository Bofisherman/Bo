from django.contrib import admin
from django.http import HttpResponse
from django.urls import path
from django.views.decorators.http import require_safe
from shop import views
from shop.models import Product, ProductAsset


@require_safe
def cloud_photo(request, name):
    public = Product.objects.filter(photo=name, active=True, variants__active=True).exists()
    if not public and not (request.user.is_active and request.user.is_staff and
                           request.user.has_perm("shop.view_product")):
        from django.http import Http404
        raise Http404
    from django.shortcuts import get_object_or_404
    asset = get_object_or_404(ProductAsset, name=name)
    response = HttpResponse(bytes(asset.data), content_type="image/webp")
    response["Cache-Control"] = "private, no-store" if not public else "public, max-age=300"
    return response


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("story-cover/", views.story_cover, name="story_cover"),
    path("shop/", views.catalog, name="catalog"),
    path("shop/<slug:slug>/", views.detail, name="detail"),
    path("bag/", views.cart, name="cart"),
    path("bag/add/", views.add, name="add"),
    path("bag/<int:pk>/", views.update, name="update"),
    path("checkout/", views.preview_checkout, name="checkout"),
    path("media/<path:name>", cloud_photo, name="cloud_photo"),
    path("healthz/", lambda request: HttpResponse("ok", content_type="text/plain")),
    path("robots.txt", lambda request: HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")),
]

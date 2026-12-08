from django.urls import path
from . import views
urlpatterns = [
    path("", views.home, name="home"), path("shop/", views.catalog, name="catalog"),
    path("shop/<slug:slug>/", views.detail, name="detail"), path("bag/", views.cart, name="cart"),
    path("bag/add/", views.add, name="add"), path("bag/<int:pk>/", views.update, name="update"),
    path("checkout/", views.checkout, name="checkout"), path("orders/<uuid:pk>/", views.receipt, name="receipt"),
    path("payments/webhook/", views.webhook, name="webhook"),
]

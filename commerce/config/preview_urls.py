"""Only the read-only pages used for the static export."""
from django.urls import path
from shop import views

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", views.catalog, name="catalog"),
    path("shop/<slug:slug>/", views.detail, name="detail"),
]

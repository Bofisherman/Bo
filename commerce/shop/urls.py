from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from . import views, accounts
urlpatterns = [
    path("account/", accounts.account, name="account"),
    path("account/register/", accounts.register, name="register"),
    path("account/check-email/", accounts.verification_sent, name="verification_sent"),
    path("account/verify/<str:token>/", accounts.verify_email, name="verify_email"),
    path("account/login/", auth_views.LoginView.as_view(template_name="shop/login.html", redirect_authenticated_user=True), name="login"),
    path("account/logout/", auth_views.LogoutView.as_view(next_page=reverse_lazy("home")), name="logout"),
    path("account/password/", auth_views.PasswordChangeView.as_view(template_name="shop/password_change.html", success_url=reverse_lazy("account")), name="password_change"),

    path("", views.home, name="home"),
    path("story-cover/", views.story_cover, name="story_cover"), path("shop/", views.catalog, name="catalog"),
    path("shop/<slug:slug>/", views.detail, name="detail"), path("bag/", views.cart, name="cart"),
    path("bag/add/", views.add, name="add"), path("bag/<int:pk>/", views.update, name="update"),
    path("checkout/", views.checkout, name="checkout"), path("orders/<uuid:pk>/", views.receipt, name="receipt"),
    path("payments/webhook/", views.webhook, name="webhook"),
]

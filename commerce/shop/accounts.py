"""Customer accounts. Staff authentication remains in Django Admin."""
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django import forms
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(help_text="Used for account contact. Email verification is not yet enabled in this preview.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        return self.cleaned_data["email"].strip()


@never_cache
def register(request):
    if request.user.is_authenticated:
        return redirect("account")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("account")
    return render(request, "shop/register.html", {"form": form})


@login_required
@never_cache
def account(request):
    orders = request.user.shop_orders.order_by("-created")
    return render(request, "shop/account.html", {"orders": orders})

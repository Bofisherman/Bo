"""Inbox-first customer registration; staff accounts remain independently provisioned."""
import hashlib
import logging
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import EmailChallenge, VerifiedEmail

logger = logging.getLogger(__name__)
TOKEN_AGE = timedelta(minutes=30)
RESEND_DELAY = timedelta(minutes=2)


class EmailRegistrationForm(forms.Form):
    email = forms.EmailField(max_length=254, label="Email address")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class CompleteRegistrationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username",)


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _send_registration(email):
    """Reserve one challenge per address; never create an account before proof."""
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    with transaction.atomic():
        if VerifiedEmail.objects.filter(email_key=email).exists():
            return
        challenge, created = EmailChallenge.objects.select_for_update().get_or_create(
            email_key=email,
            defaults={"token_digest": _hash(token), "sent_at": now, "expires_at": now + TOKEN_AGE},
        )
        if not created:
            if now - challenge.sent_at < RESEND_DELAY:
                return
            challenge.token_digest = _hash(token)
            challenge.sent_at = now
            challenge.expires_at = now + TOKEN_AGE
            challenge.save(update_fields=["token_digest", "sent_at", "expires_at"])
    url = settings.SHOP_ORIGIN + reverse("verify_email", args=[token])
    try:
        send_mail(
            "Verify your email — BOZ",
            "To create a BOZ account, open this link and choose your username and password:\n\n"
            + url + "\n\nThis link expires in 30 minutes. If you did not request it, ignore this message.",
            settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False,
        )
    except Exception:
        # Do not log the email address or token. Allow a retry after delivery failure.
        EmailChallenge.objects.filter(email_key=email, token_digest=_hash(token)).delete()
        logger.warning("BOZ verification mail delivery failed")
        raise


@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("account")
    if not settings.SHOP_REGISTRATION_ENABLED:
        return render(request, "shop/registration_unavailable.html", status=503)
    form = EmailRegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            _send_registration(form.cleaned_data["email"])
        except Exception:
            return render(request, "shop/registration_unavailable.html", status=503)
        return redirect("verification_sent")
    return render(request, "shop/register.html", {"form": form})


@never_cache
def verification_sent(request):
    return render(request, "shop/verification_sent.html")


@never_cache
@require_http_methods(["GET", "POST"])
def verify_email(request, token):
    if request.user.is_authenticated:
        return redirect("account")
    if not settings.SHOP_REGISTRATION_ENABLED:
        return render(request, "shop/registration_unavailable.html", status=503)
    challenge = EmailChallenge.objects.filter(token_digest=_hash(token), expires_at__gt=timezone.now()).first()
    form = CompleteRegistrationForm(request.POST if request.method == "POST" else None)
    if not challenge:
        response = render(request, "shop/verify_email.html", {"invalid": True}, status=400)
    elif request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                current = EmailChallenge.objects.select_for_update().filter(
                    pk=challenge.pk, token_digest=_hash(token), expires_at__gt=timezone.now(),
                ).first()
                if not current or VerifiedEmail.objects.filter(email_key=challenge.email_key).exists():
                    response = render(request, "shop/verify_email.html", {"invalid": True}, status=400)
                else:
                    user = form.save(commit=False)
                    user.email = current.email_key
                    user.save()
                    VerifiedEmail.objects.create(user=user, email_key=current.email_key)
                    current.delete()
                    response = redirect("account")
            if response.status_code == 302:
                login(request, user, backend="shop.authentication.VerifiedEmailBackend")
        except IntegrityError:
            form.add_error(None, "This username or email is already in use. Please try again.")
            response = render(request, "shop/verify_email.html", {"form": form, "email": challenge.email_key})
    else:
        response = render(request, "shop/verify_email.html", {"form": form, "email": challenge.email_key})
    response["Referrer-Policy"] = "no-referrer"
    return response


@login_required
@never_cache
def account(request):
    orders = request.user.shop_orders.order_by("-created")
    return render(request, "shop/account.html", {"orders": orders})

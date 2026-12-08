from django.contrib.auth.backends import ModelBackend
from .models import VerifiedEmail


class VerifiedEmailBackend(ModelBackend):
    """Require verified email for every customer login and session lookup."""
    def user_can_authenticate(self, user):
        if not super().user_can_authenticate(user):
            return False
        if user.is_staff or user.is_superuser:
            # Staff accounts are provisioned through the admin/CLI.
            return True
        return VerifiedEmail.objects.filter(
            user_id=user.pk, email_key=user.email.strip().lower(),
        ).exists()

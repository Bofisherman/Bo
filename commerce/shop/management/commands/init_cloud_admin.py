import os
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the first cloud superuser from environment variables, without logging credentials."

    def handle(self, *args, **options):
        if not getattr(settings, "BOZ_DYNAMIC_PREVIEW", False):
            raise CommandError("Only use with dynamic settings.")
        User = get_user_model()
        if User.objects.filter(is_superuser=True).exists():
            return
        username = os.getenv("DJANGO_SUPERUSER_USERNAME")
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD")
        if not username or not password:
            raise CommandError("Configure initial administrator username and password.")
        user = User(username=username, email=os.getenv("DJANGO_SUPERUSER_EMAIL", ""),
                    is_staff=True, is_superuser=True)
        validate_password(password, user)
        user.set_password(password)
        user.full_clean(exclude=["password"])
        user.save()
        self.stdout.write("Initial administrator created.")

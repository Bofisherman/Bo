import uuid
from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, FileExtensionValidator
from decimal import Decimal

class Product(models.Model):
    class Category(models.TextChoices):
        SOFT = "soft", "Softbaits"
        HARD = "hard", "Hardbaits"
        GEAR = "gear", "Accessories"
        RODS = "rods", "Rods"
        REELS = "reels", "Reels"
        LINE = "line", "Line & leaders"
        TERMINAL = "terminal", "Hooks & terminal tackle"
        APPAREL = "apparel", "Apparel"
    name = models.CharField(max_length=130)
    slug = models.SlugField(unique=True)
    category = models.CharField(max_length=12, choices=Category.choices)
    description = models.TextField()
    photo = models.ImageField(upload_to="products/", blank=True, validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])], help_text="Upload your own product photo (JPG, PNG or WebP).")
    image_url = models.URLField(blank=True, help_text="Optional image URL used only when no photo is uploaded.")
    active = models.BooleanField(default=True)
    bestseller = models.BooleanField(default=False, help_text="Curated pick for the Bestsellers collection; not a measured sales ranking.")
    created = models.DateTimeField(auto_now_add=True)
    @property
    def illustration(self):
        return f"shop/{self.category if self.category in ('soft', 'hard') else 'gear'}.svg"
    def __str__(self): return self.name

class Variant(models.Model):
    product = models.ForeignKey(Product, related_name="variants", on_delete=models.PROTECT)
    sku = models.CharField(max_length=48, unique=True)
    colour = models.CharField(max_length=64)
    size = models.CharField(max_length=32)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    compare_at_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Optional reference price, higher than the current price; leave blank when not on sale.",
        validators=[MinValueValidator(Decimal("0.01"))])
    stock = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def __str__(self): return f"{self.product} / {self.colour} / {self.size}"
    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name="variant_price_positive"),
            models.CheckConstraint(condition=models.Q(compare_at_price__isnull=True) |
                models.Q(compare_at_price__gt=models.F("price")), name="variant_reference_price_higher"),
        ]

class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"
        SHIPPED = "shipped", "Shipped"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="shop_orders")
    checkout_token = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    email = models.EmailField()
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    postcode = models.CharField(max_length=20)
    city = models.CharField(max_length=100)
    country = models.CharField(max_length=2, default="DE")
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    shipping = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    payment_method = models.CharField(max_length=12, default="demo")
    stripe_session = models.CharField(max_length=255, blank=True, null=True, unique=True)
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return str(self.pk)

class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT)
    name = models.CharField(max_length=240)
    sku = models.CharField(max_length=48)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    @property
    def total(self): return self.quantity * self.unit_price


class VerifiedEmail(models.Model):
    """An email address is attached to exactly one account after inbox proof."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="verified_email")
    email_key = models.CharField(max_length=254, unique=True)
    verified_at = models.DateTimeField(auto_now_add=True)


class EmailChallenge(models.Model):
    """Only a hash of the one-time registration token is persisted."""
    email_key = models.CharField(max_length=254, unique=True)
    token_digest = models.CharField(max_length=64, unique=True)
    sent_at = models.DateTimeField()
    expires_at = models.DateTimeField()


class ProductAsset(models.Model):
    """Optimized product media persisted across free hosting restarts."""
    name = models.CharField(max_length=100, primary_key=True)
    data = models.BinaryField()


class StoryCover(models.Model):
    """Single public story cover, managed separately from source control."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    data = models.BinaryField(editable=False)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="single_story_cover")]
        verbose_name = "Our Story cover"
        verbose_name_plural = "Our Story cover"

    def __str__(self):
        return "Our Story cover"

import json
from django import forms
from PIL import Image
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.http import JsonResponse, QueryDict
from django.utils.datastructures import MultiValueDict
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.db.models import Count, Q
from django.utils.html import format_html
from .models import Product, Variant, Order, OrderItem, StoryCover
from .publication import prepare_catalog
from .git_publish import publish_catalog, PublishError
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied

class VariantInline(admin.TabularInline):
    model = Variant
    extra = 0

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_FORM_BYTES = 128 * 1024


class ProductAdminForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = "__all__"
        help_texts = {"photo": "Choose a JPG, PNG or WebP image (up to 10 MB). The image is saved with the product when you click Save."}

    def clean_photo(self):
        photo = self.cleaned_data["photo"]
        if isinstance(photo, UploadedFile):
            if photo.size > MAX_PHOTO_BYTES:
                raise forms.ValidationError("Choose an image under 10 MB.")
            if getattr(getattr(photo, "image", None), "format", None) not in {
                "JPEG", "PNG", "WEBP"
            }:
                raise forms.ValidationError("Choose a valid JPG, PNG or WebP.")
        return photo


class BinaryPhotoAdmin(admin.ModelAdmin):

    @method_decorator(csrf_protect)
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        """One-step binary save, using the standard Django admin form and inlines.

        The browser sends a bounded JSON form header followed by image bytes.
        Django's normal header/cookie CSRF check, admin permissions, validation,
        transactions, messages and redirect behavior remain in force.
        """
        if request.method != "POST" or request.content_type != "application/octet-stream":
            return super().changeform_view(request, object_id, form_url, extra_context)

        if object_id is None:
            allowed = self.has_add_permission(request)
        else:
            obj = self.get_object(request, object_id)
            if obj is None:
                return JsonResponse({"error": "Product not found."}, status=404)
            allowed = self.has_change_permission(request, obj)
        if not allowed:
            return JsonResponse({"error": "Permission denied."}, status=403)

        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
            if length < 4 or length > 4 + MAX_FORM_BYTES + MAX_PHOTO_BYTES:
                return JsonResponse({"error": "Invalid or oversized upload (10 MB maximum)."}, status=413)
            prefix = request.read(4)
            header_size = int.from_bytes(prefix, "big")
            if len(prefix) != 4 or not 0 < header_size <= MAX_FORM_BYTES:
                raise ValueError
            header = request.read(header_size)
            if len(header) != header_size:
                raise ValueError
            metadata = json.loads(header.decode("utf-8"))
            fields = metadata["fields"]
            filename = metadata["filename"]
            if (not isinstance(fields, list) or not isinstance(filename, str)
                or not filename or len(filename) > 255):
                raise ValueError
            field_limit = settings.DATA_UPLOAD_MAX_NUMBER_FIELDS or 1000
            if len(fields) > field_limit:
                raise ValueError
            post = QueryDict("", mutable=True)
            for field in fields:
                if (not isinstance(field, list) or len(field) != 2
                    or not all(isinstance(value, str) for value in field)
                    or len(field[0]) > 256 or field[0] == "photo"):
                    raise ValueError
                post.appendlist(*field)
            if "_popup" in post:
                raise ValueError
            expected = length - 4 - header_size
            if not 0 < expected <= MAX_PHOTO_BYTES:
                raise ValueError
            data = request.read(expected + 1)
            if len(data) != expected:
                raise ValueError
            uploaded = SimpleUploadedFile(filename, data)
        except (ValueError, TypeError, KeyError, OSError, AttributeError, SuspiciousFileOperation):
            return JsonResponse({"error": "Incomplete or invalid upload. Please choose the photo again."}, status=400)

        # Adapt the binary request to Django's standard form API. This runs
        # after CSRF and permission checks, not instead of them.
        request.POST = post
        request._files = MultiValueDict({
            "photo": [uploaded]
        })
        response = super().changeform_view(request, object_id, form_url, extra_context)
        if response.status_code in (301, 302, 303):
            return JsonResponse({"redirect": response["Location"]})
        context = getattr(response, "context_data", {})
        if response.status_code == 200 and "adminform" in context:
            form = context["adminform"].form
            errors = [f"{form.fields[name].label or name}: {message}" if name in form.fields else str(message)
                      for name, items in form.errors.items() for message in items]
            for inline in context.get("inline_admin_formsets", []):
                formset = inline.formset
                errors.extend(str(message) for message in formset.non_form_errors())
                for index, row in enumerate(formset.errors, 1):
                    for name, items in row.items():
                        errors.extend(f"Variant {index}, {name}: {message}" for message in items)
            return JsonResponse({"errors": errors or ["Check the form and try again."]}, status=400)
        return JsonResponse({"error": "Save could not be completed. Check the product list before retrying."},
                            status=400)

@admin.register(Product)
class ProductAdmin(BinaryPhotoAdmin):
    change_form_template = "admin/shop/product/change_form.html"
    form = ProductAdminForm

    def can_publish(self, request):
        return (settings.DEBUG and request.user.is_superuser and
                request.META.get("REMOTE_ADDR") in {"127.0.0.1", "::1"})

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, extra_context={
            **(extra_context or {}), "can_publish": self.can_publish(request),
            "dynamic_preview": getattr(settings, "BOZ_DYNAMIC_PREVIEW", False)})

    def get_urls(self):
        return [path("publish/", self.admin_site.admin_view(self.publish_view),
                     name="shop_product_publish")] + super().get_urls()

    def publish_view(self, request):
        if not self.can_publish(request):
            raise PermissionDenied
        products = Product.objects.annotate(
            variant_total=Count("variants", filter=Q(variants__active=True))
        ).order_by("name")
        if request.method == "POST":
            if request.POST.get("confirm") != "yes":
                self.message_user(request, "Confirm that this replaces the public collection.", messages.ERROR)
            else:
                ids = request.POST.getlist("products")
                selected = products.filter(pk__in=ids) if all(i.isascii() and i.isdigit() and len(i) <= 18 for i in ids) else products.none()
                if not ids or selected.count() != len(set(ids)):
                    self.message_user(request, "Select at least one valid product.", messages.ERROR)
                else:
                    try:
                        count, sha = publish_catalog(selected)
                    except (PublishError, ValueError, OSError) as exc:
                        self.message_user(request, str(exc), messages.ERROR)
                    else:
                        self.message_user(request, f"Published {count} product(s) to GitHub ({sha[:8]}). "
                                          "Render will update the website after its build succeeds.", messages.SUCCESS)
                        return redirect(reverse("admin:shop_product_changelist"))
        return TemplateResponse(request, "admin/shop/product/publish.html", {
            **self.admin_site.each_context(request), "title": "Publish collection",
            "opts": self.model._meta, "products": products,
            "chosen": request.POST.getlist("products") if request.method == "POST" else
                      [str(p.pk) for p in products if p.active and p.variant_total],
        })

    change_list_template = "admin/shop/product/change_list.html"
    actions = ["prepare_website_release"]

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not (settings.DEBUG and request.user.is_superuser):
            actions.pop("prepare_website_release", None)
        return actions

    @admin.action(description="Prepare website release (replace public collection)")
    def prepare_website_release(self, request, queryset):
        if not (settings.DEBUG and request.user.is_superuser):
            self.message_user(request, "Only the local superuser can prepare a release.", messages.ERROR)
            return
        try:
            count = prepare_catalog(queryset)
        except (ValueError, OSError) as exc:
            self.message_user(request, f"Release not prepared: {exc}", messages.ERROR)
            return
        self.message_user(request, f"Prepared {count} product(s) in published_catalog.json. "
                          "Review the static preview, then commit and push the file to publish.", messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        previous = Product.objects.filter(pk=obj.pk).values_list("photo", flat=True).first() if change else ""
        super().save_model(request, obj, form, change)
        if getattr(settings, "BOZ_DYNAMIC_PREVIEW", False) and previous and previous != obj.photo.name:
            from .models import ProductAsset
            if not Product.objects.filter(photo=previous).exists():
                ProductAsset.objects.filter(name=previous).delete()

    list_display = ("thumbnail", "name", "category", "variant_count", "bestseller", "active", "created")
    list_display_links = ("thumbnail", "name")
    list_per_page = 30
    ordering = ("-created",)
    readonly_fields = ("thumbnail", "created")
    fieldsets = (("Product identity", {"fields": ("name", "slug", "category", "bestseller", "active")}),
                 ("Product information", {"fields": ("description",)}),
                 ("Photography", {"fields": ("thumbnail", "photo", "image_url")}),
                 ("Record", {"fields": ("created",)}))
    list_filter = ("category", "bestseller", "active")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [VariantInline]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            active_variants=Count("variants", filter=Q(variants__active=True)))

    @admin.display(description="Photo")
    def thumbnail(self, obj):
        if obj and obj.photo:
            return format_html('<img src="{}" alt="" class="studio-thumbnail">', obj.photo.url)
        return "—"

    @admin.display(description="Active variants", ordering="active_variants")
    def variant_count(self, obj):
        return obj.active_variants


class StockLevelFilter(admin.SimpleListFilter):
    title = "stock level (active collection)"
    parameter_name = "stock_level"

    def lookups(self, request, model_admin):
        return (("low", "Low: 1–5 units"), ("out", "Sold out"), ("healthy", "6+ units"))

    def queryset(self, request, queryset):
        if self.value() not in {"low", "out", "healthy"}:
            return queryset
        queryset = queryset.filter(active=True, product__active=True)
        if self.value() == "low":
            return queryset.filter(stock__gt=0, stock__lte=5)
        if self.value() == "out":
            return queryset.filter(stock=0)
        return queryset.filter(stock__gte=6)

@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "colour", "size", "stock", "price", "compare_at_price", "active")
    list_filter = (StockLevelFilter, "active", "product__category")
    list_select_related = ("product",)
    list_per_page = 40
    ordering = ("product__name", "sku")
    search_fields = ("sku", "product__name")

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("variant", "name", "sku", "unit_price", "quantity")
    def has_add_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "created", "email", "total", "status", "payment_method")
    list_filter = ("status", "payment_method", "created")
    date_hierarchy = "created"
    ordering = ("-created",)
    search_fields = ("id", "email")
    readonly_fields = tuple(field.name for field in Order._meta.fields)
    inlines = [OrderItemInline]
    actions = ["mark_shipped"]
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    @admin.action(description="Mark paid orders shipped")
    def mark_shipped(self, request, queryset):
        count = queryset.filter(status=Order.Status.PAID).update(status=Order.Status.SHIPPED)
        self.message_user(request, f"{count} paid development order(s) marked shipped.", messages.SUCCESS)

class StoryCoverForm(forms.ModelForm):
    photo = forms.ImageField(required=True, help_text="JPG, PNG or WebP, up to 10 MB. This photo will be visible to website visitors, but never committed to GitHub.")

    class Meta:
        model = StoryCover
        fields = ()

    def clean_photo(self):
        from .cloud_media import encode_photo
        photo = self.cleaned_data["photo"]
        if photo.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("Choose an image under 10 MB.")
        try:
            self.encoded_photo = encode_photo(photo)
        except (ValueError, OSError, Image.DecompressionBombError):
            raise forms.ValidationError("Choose a valid JPG, PNG or WebP within 40 megapixels.")
        return photo

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.data = self.encoded_photo
        if commit:
            obj.save()
        return obj


@admin.register(StoryCover)
class StoryCoverAdmin(BinaryPhotoAdmin):
    form = StoryCoverForm
    change_form_template = "admin/shop/product/change_form.html"
    fields = ("current_cover", "photo")
    readonly_fields = ("current_cover",)
    list_display = ("__str__", "updated")
    actions = None

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not StoryCover.objects.exists()

    @admin.display(description="Current cover")
    def current_cover(self, obj):
        if obj and obj.pk and obj.data:
            return format_html('<img src="{}" alt="Current story cover" style="max-width: min(100%, 560px); height:auto;">', reverse("story_cover"))
        return "Default landscape used until you save your cover."

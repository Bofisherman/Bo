from django.contrib import admin, messages
from django.db.models import Count, Q
from django.utils.html import format_html
from .models import Product, Variant, Order, OrderItem

class VariantInline(admin.TabularInline):
    model = Variant
    extra = 0

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("thumbnail", "name", "category", "variant_count", "active", "created")
    list_per_page = 30
    ordering = ("-created",)
    readonly_fields = ("thumbnail", "created")
    fieldsets = (("Product identity", {"fields": ("name", "slug", "category", "active")}),
                 ("Product information", {"fields": ("description",)}),
                 ("Photography", {"fields": ("thumbnail", "photo", "image_url")}),
                 ("Record", {"fields": ("created",)}))
    list_filter = ("category", "active")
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
    list_display = ("sku", "product", "colour", "size", "stock", "price", "active")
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


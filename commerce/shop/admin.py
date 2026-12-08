from django.contrib import admin
from .models import Product, Variant, Order, OrderItem

class VariantInline(admin.TabularInline):
    model = Variant
    extra = 0

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "active")
    list_filter = ("category", "active")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [VariantInline]

@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "colour", "size", "stock", "price", "active")
    list_filter = ("active", "product__category")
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
    list_filter = ("status", "payment_method")
    search_fields = ("id", "email")
    readonly_fields = tuple(field.name for field in Order._meta.fields)
    inlines = [OrderItemInline]
    actions = ["mark_shipped"]
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    @admin.action(description="Mark paid orders shipped")
    def mark_shipped(self, request, queryset):
        queryset.filter(status=Order.Status.PAID).update(status=Order.Status.SHIPPED)

admin.site.site_header = "BO FISHERMANN / Studio"


from django.contrib import admin, messages
from django.utils import timezone

from .models import Product, Order, RefundRequest


class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'price', 'category', 'in_stock']


class OrderAdmin(admin.ModelAdmin):
    list_display = [
        'user',
        'product_name',
        'amount',
        'status',
        'carrier',
        'tracking_number'
    ]


@admin.register(RefundRequest)
class RefundRequestAdmin(admin.ModelAdmin):

    list_display = [
        'id',
        'order',
        'user',
        'reason',
        'status',
        'created_at',
        'processed_at'
    ]

    list_filter = ['status', 'created_at', 'processed_at']

    search_fields = [
        'user__username',
        'order__id',
        'order__product_name'
    ]

    readonly_fields = ['created_at', 'processed_at']

    actions = [
        'approve_refunds',
        'reject_refunds'
    ]

    @admin.action(description="Approve and automatically process refunds")
    def approve_refunds(self, request, queryset):

        updated = 0

        for refund in queryset.filter(status='pending'):

            refund.status = 'processing'
            refund.save(update_fields=['status'])

            # Simulated processing only. No actual money transfer.
            refund.status = 'processed'
            refund.processed_at = timezone.now()

            refund.save(
                update_fields=['status', 'processed_at']
            )

            updated += 1

        self.message_user(
            request,
            f"{updated} refund request(s) approved and simulated processing completed.",
            messages.SUCCESS
        )

    @admin.action(description="Reject selected refund requests")
    def reject_refunds(self, request, queryset):

        updated = queryset.filter(
            status='pending'
        ).update(status='rejected')

        self.message_user(
            request,
            f"{updated} refund request(s) rejected.",
            messages.SUCCESS
        )


admin.site.register(Product, ProductAdmin)
admin.site.register(Order, OrderAdmin)

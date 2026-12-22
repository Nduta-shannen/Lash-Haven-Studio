import logging

from django.contrib import admin
from .models import Appointment, AppointmentSlot, GalleryImage, OfflinePayment, Payment, Profile, Service, SocialLink, Testimonial


logger = logging.getLogger('django.request')


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):

    list_display = ('full_name', 'email', 'phone_number')

    search_fields = ('full_name', 'email', 'phone_number')

    list_filter = ('email',)


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'price_is_sample', 'duration_minutes', 'is_active', 'display_order')
    list_editable = ('price', 'price_is_sample', 'is_active', 'display_order')
    search_fields = ('name', 'description')
    list_filter = ('is_active',)

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except Exception:
            logger.exception('Unhandled exception in service admin form')
            raise


@admin.register(GalleryImage)
class GalleryImageAdmin(admin.ModelAdmin):
    list_display = ('caption', 'alt_text', 'display_order', 'is_active')
    list_editable = ('display_order', 'is_active')
    search_fields = ('caption', 'alt_text')
    list_filter = ('is_active',)


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ('client_name', 'is_sample', 'display_order', 'is_active')
    list_editable = ('display_order', 'is_active')
    search_fields = ('client_name', 'quote')
    list_filter = ('is_active', 'is_sample')


@admin.register(SocialLink)
class SocialLinkAdmin(admin.ModelAdmin):
    list_display = ('name', 'url', 'display_order', 'is_active')
    list_editable = ('display_order', 'is_active')
    search_fields = ('name', 'url')
    list_filter = ('is_active',)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('starts_at', 'ends_at', 'service', 'customer_name', 'customer_phone', 'status', 'deposit_status')
    date_hierarchy = 'starts_at'
    search_fields = ('reference', 'customer_name', 'customer_phone', 'customer_email')
    list_filter = ('status', 'service')
    list_select_related = ('service',)
    ordering = ('starts_at',)
    list_per_page = 50

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('payments')

    @admin.display(description='Deposit')
    def deposit_status(self, obj):
        payments = list(obj.payments.all())
        return payments[0].get_status_display() if payments else 'Not started'

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.status == Appointment.Status.CONFIRMED:
            obj.reserved_slots.update(expires_at=None)
        elif obj.status in (Appointment.Status.CANCELLED, Appointment.Status.COMPLETED):
            obj.reserved_slots.all().delete()


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'appointment', 'amount', 'phone_number', 'status', 'mpesa_receipt_number', 'created_at')
    search_fields = ('checkout_request_id', 'merchant_request_id', 'mpesa_receipt_number', 'appointment__customer_name')
    list_filter = ('status', 'created_at')
    readonly_fields = ('created_at', 'updated_at', 'checkout_request_id', 'merchant_request_id', 'mpesa_receipt_number')


@admin.register(OfflinePayment)
class OfflinePaymentAdmin(admin.ModelAdmin):
    list_display = ('appointment', 'amount', 'method', 'reference', 'recorded_by', 'created_at')
    list_filter = ('method', 'created_at')
    search_fields = ('appointment__customer_name', 'reference', 'recorded_by')
    readonly_fields = ('appointment', 'amount', 'method', 'reference', 'note', 'recorded_by', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



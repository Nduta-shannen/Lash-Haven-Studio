from django.contrib import admin
from .models import Appointment, AppointmentSlot, Payment, Profile, Service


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


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('reference', 'service', 'customer_name', 'starts_at', 'status')
    search_fields = ('reference', 'customer_name', 'customer_phone', 'customer_email')
    list_filter = ('status', 'starts_at', 'service')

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



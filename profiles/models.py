from django.db import models
from django.utils import timezone
import uuid

class Profile(models.Model):
    full_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone_number = models.CharField(max_length=15)
    bio = models.TextField(default="", blank=True)

    def __str__(self):
        return self.full_name

    def has_phone_number(self):
       return bool(self.phone_number)


class Service(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField()
    price = models.DecimalField(max_digits=8, decimal_places=2)
    price_is_sample = models.BooleanField(default=True)
    duration_minutes = models.PositiveSmallIntegerField()
    image = models.ImageField(upload_to='services/', blank=True)
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('display_order', 'name')
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name='service_price_nonnegative'),
            models.CheckConstraint(condition=models.Q(duration_minutes__gt=0), name='service_duration_positive'),
        ]

    def __str__(self):
        return self.name


class GalleryImage(models.Model):
    image = models.ImageField(
        upload_to='gallery/',
        help_text='Upload photos you own or have permission to publish.',
    )
    alt_text = models.CharField(max_length=180)
    caption = models.CharField(max_length=180, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ('display_order', 'id')
        verbose_name = 'gallery image'
        verbose_name_plural = 'gallery images'

    def __str__(self):
        return self.caption or self.alt_text


class Testimonial(models.Model):
    client_name = models.CharField(max_length=100)
    quote = models.TextField()
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    is_sample = models.BooleanField(default=False)

    class Meta:
        ordering = ('display_order', 'id')

    def __str__(self):
        return f'Review from {self.client_name}'


class SocialLink(models.Model):
    name = models.CharField(max_length=40, unique=True)
    url = models.URLField()
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ('display_order', 'name')

    def __str__(self):
        return self.name


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = 'pending_payment', 'Pending payment'
        CONFIRMED = 'confirmed', 'Confirmed'
        PAYMENT_REVIEW = 'payment_review', 'Payment requires review'
        CANCELLED = 'cancelled', 'Cancelled'
        COMPLETED = 'completed', 'Completed'

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payment_status_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name='appointments')
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20)
    customer_email = models.EmailField()
    mpesa_phone = models.CharField(max_length=20)
    service_price = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    deposit_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    remaining_balance = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_PAYMENT)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    studio_notes = models.TextField(max_length=4000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('starts_at',)
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='appointment_end_after_start'),
            models.CheckConstraint(condition=models.Q(service_price__gte=0), name='appointment_price_nonnegative'),
            models.CheckConstraint(condition=models.Q(deposit_amount__gte=0), name='appointment_deposit_nonnegative'),
            models.CheckConstraint(condition=models.Q(remaining_balance__gte=0), name='appointment_balance_nonnegative'),
            models.CheckConstraint(condition=models.Q(deposit_amount__lte=models.F('service_price')), name='appointment_deposit_within_price'),
            models.CheckConstraint(condition=models.Q(service_price=models.F('deposit_amount') + models.F('remaining_balance')), name='appointment_amounts_balance'),
        ]

    def __str__(self):
        return f'{self.service.name} for {self.customer_name} at {self.starts_at}'


class OfflinePayment(models.Model):
    class Method(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK_TRANSFER = 'bank_transfer', 'Bank transfer'
        OTHER = 'other', 'Other'

    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name='offline_payments')
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reference = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='offline_payment_amount_positive'),
        ]

    def __str__(self):
        return f'{self.get_method_display()} KES {self.amount} for {self.appointment}'


class AppointmentSlot(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name='reserved_slots')
    slot_start = models.DateTimeField(unique=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.slot_start} reserved for {self.appointment.reference}'


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCEEDED = 'succeeded', 'Succeeded'
        FAILED = 'failed', 'Failed'
        EXPIRED = 'expired', 'Expired'

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    phone_number = models.CharField(max_length=12)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField(default=timezone.now)
    merchant_request_id = models.CharField(max_length=100, null=True, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    mpesa_receipt_number = models.CharField(max_length=30, unique=True, null=True, blank=True)
    result_code = models.CharField(max_length=12, blank=True)
    result_description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='payment_amount_positive'),
            models.UniqueConstraint(
                fields=('appointment',),
                condition=models.Q(status='pending'),
                name='one_pending_payment_per_appointment',
            ),
            models.UniqueConstraint(
                fields=('appointment',),
                condition=models.Q(status='succeeded'),
                name='one_successful_payment_per_appointment',
            ),
        ]

    def __str__(self):
        return f'{self.appointment.reference}: KES {self.amount} ({self.get_status_display()})'



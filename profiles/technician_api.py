import json
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .availability import get_available_slots
from .models import Appointment, AppointmentSlot, OfflinePayment, Payment


def _authorized(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        configured_key = settings.TECHNICIAN_API_KEY
        if not configured_key:
            return JsonResponse({'error': 'Technician API is not configured.'}, status=503)
        supplied = request.headers.get('Authorization', '')
        expected = f'Bearer {configured_key}'
        if not secrets.compare_digest(supplied, expected):
            return JsonResponse({'error': 'Authentication required.'}, status=401)
        return view(request, *args, **kwargs)

    return wrapped


def _appointment_queryset():
    return Appointment.objects.select_related('service').prefetch_related('payments', 'offline_payments')


def _money(value):
    return str(value.quantize(Decimal('0.01')))


def _serialize_appointment(appointment):
    mpesa_payments = [
        {
            'amount': _money(payment.amount),
            'status': payment.status,
            'status_display': payment.get_status_display(),
            'receipt': payment.mpesa_receipt_number,
            'created_at': timezone.localtime(payment.created_at).isoformat(),
        }
        for payment in appointment.payments.all()
    ]
    offline_payments = [
        {
            'amount': _money(payment.amount),
            'method': payment.method,
            'method_display': payment.get_method_display(),
            'reference': payment.reference,
            'note': payment.note,
            'recorded_by': payment.recorded_by,
            'created_at': timezone.localtime(payment.created_at).isoformat(),
        }
        for payment in appointment.offline_payments.all()
    ]
    successful_mpesa_total = sum(
        (payment.amount for payment in appointment.payments.all() if payment.status == Payment.Status.SUCCEEDED),
        Decimal('0.00'),
    )
    offline_total = sum(
        (payment.amount for payment in appointment.offline_payments.all()),
        Decimal('0.00'),
    )
    return {
        'reference': str(appointment.reference),
        'service': appointment.service.name,
        'customer_name': appointment.customer_name,
        'customer_phone': appointment.customer_phone,
        'customer_email': appointment.customer_email,
        'mpesa_phone': appointment.mpesa_phone,
        'starts_at': timezone.localtime(appointment.starts_at).isoformat(),
        'ends_at': timezone.localtime(appointment.ends_at).isoformat(),
        'status': appointment.status,
        'status_display': appointment.get_status_display(),
        'service_price': _money(appointment.service_price),
        'deposit_amount': _money(appointment.deposit_amount),
        'remaining_balance': _money(appointment.remaining_balance),
        'studio_notes': appointment.studio_notes,
        'mpesa_payments': mpesa_payments,
        'offline_payments': offline_payments,
        'amount_paid': _money(successful_mpesa_total + offline_total),
        'balance_due': _money(max(Decimal('0.00'), appointment.service_price - successful_mpesa_total - offline_total)),
    }


def _parse_json(request):
    try:
        body = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None, JsonResponse({'error': 'Send a valid JSON request body.'}, status=400)
    if not isinstance(body, dict):
        return None, JsonResponse({'error': 'The request body must be a JSON object.'}, status=400)
    return body, None


@require_GET
@_authorized
def appointment_list(request):
    today = timezone.localdate()
    try:
        start_day = date.fromisoformat(request.GET.get('start_date', today.isoformat()))
        end_day = date.fromisoformat(request.GET.get('end_date', (today + timedelta(days=30)).isoformat()))
    except ValueError:
        return JsonResponse({'error': 'Dates must use YYYY-MM-DD format.'}, status=400)
    if end_day < start_day:
        return JsonResponse({'error': 'The end date must be on or after the start date.'}, status=400)
    if end_day - start_day > timedelta(days=366):
        return JsonResponse({'error': 'Choose a date range of one year or less.'}, status=400)

    appointments = _appointment_queryset().filter(
        starts_at__date__gte=start_day,
        starts_at__date__lte=end_day,
    )
    return JsonResponse({
        'appointments': [_serialize_appointment(appointment) for appointment in appointments],
    })


@require_GET
@_authorized
def appointment_detail(request, appointment_reference):
    appointment = _appointment_queryset().filter(reference=appointment_reference).first()
    if appointment is None:
        return JsonResponse({'error': 'Appointment not found.'}, status=404)
    return JsonResponse({'appointment': _serialize_appointment(appointment)})


def _has_pending_mpesa(appointment):
    return appointment.payments.filter(
        status=Payment.Status.PENDING,
        expires_at__gt=timezone.now(),
    ).exists()


def _record_offline_payment(appointment, body, request):
    method = body.get('method')
    valid_methods = {choice[0] for choice in OfflinePayment.Method.choices}
    if method not in valid_methods:
        return JsonResponse({'error': 'Choose cash, bank transfer, or other as the payment method.'}, status=400)
    try:
        amount = Decimal(str(body.get('amount', '')))
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Enter a valid payment amount.'}, status=400)
    if not amount.is_finite() or amount <= 0 or amount.quantize(Decimal('0.01')) != amount:
        return JsonResponse({'error': 'Enter an amount greater than zero with no more than two decimal places.'}, status=400)
    try:
        request_id = UUID(str(body.get('request_id', '')))
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'Refresh the page and submit the payment again.'}, status=400)
    reference = str(body.get('reference', '')).strip()
    note = str(body.get('note', '')).strip()
    recorded_by = request.headers.get('X-Portal-User', '').strip()
    if len(reference) > 100 or len(note) > 255 or not recorded_by or len(recorded_by) > 150:
        return JsonResponse({'error': 'Check the payment reference, note, and signed-in staff account.'}, status=400)
    previous_payment = OfflinePayment.objects.filter(idempotency_key=request_id).first()
    if previous_payment:
        if (
            previous_payment.appointment_id == appointment.pk
            and previous_payment.amount == amount
            and previous_payment.method == method
            and previous_payment.reference == reference
            and previous_payment.note == note
            and previous_payment.recorded_by == recorded_by
        ):
            return None
        return JsonResponse({'error': 'This payment request ID has already been used.'}, status=409)
    if appointment.status in (Appointment.Status.CANCELLED, Appointment.Status.PAYMENT_REVIEW):
        return JsonResponse({'error': 'Payments cannot be recorded for cancelled or review-required appointments.'}, status=409)
    if appointment.status == Appointment.Status.PENDING_PAYMENT and (
        not appointment.hold_expires_at or appointment.hold_expires_at <= timezone.now()
    ):
        return JsonResponse({'error': 'The appointment hold expired. Create a new booking before recording payment.'}, status=409)
    if _has_pending_mpesa(appointment):
        return JsonResponse({'error': 'An M-Pesa request is still pending. Wait for its result before recording an offline payment.'}, status=409)

    mpesa_total = appointment.payments.filter(status=Payment.Status.SUCCEEDED).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    offline_total = appointment.offline_payments.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    balance_due = max(Decimal('0.00'), appointment.service_price - mpesa_total - offline_total)
    if amount > balance_due:
        return JsonResponse({'error': f'The amount exceeds the remaining balance of KES {_money(balance_due)}.'}, status=400)

    OfflinePayment.objects.create(
        appointment=appointment,
        amount=amount,
        method=method,
        idempotency_key=request_id,
        reference=reference,
        note=note,
        recorded_by=recorded_by,
    )
    return None


def _reschedule(appointment, body):
    try:
        requested_start = datetime.fromisoformat(str(body.get('starts_at', '')))
    except ValueError:
        return JsonResponse({'error': 'Enter a valid appointment date and time.'}, status=400)
    if timezone.is_naive(requested_start):
        requested_start = timezone.make_aware(requested_start, timezone.get_current_timezone())
    else:
        requested_start = timezone.localtime(requested_start)
    if requested_start.second or requested_start.microsecond:
        return JsonResponse({'error': 'Choose a time on the appointment schedule.'}, status=400)
    if appointment.status not in (Appointment.Status.CONFIRMED, Appointment.Status.PENDING_PAYMENT):
        return JsonResponse({'error': 'Only active appointments can be rescheduled.'}, status=409)
    if appointment.status == Appointment.Status.PENDING_PAYMENT and (
        not appointment.hold_expires_at or appointment.hold_expires_at <= timezone.now()
    ):
        return JsonResponse({'error': 'The payment hold expired. Create a new booking before rescheduling.'}, status=409)
    if _has_pending_mpesa(appointment):
        return JsonResponse({'error': 'An M-Pesa request is still pending. Wait for its result before rescheduling.'}, status=409)

    options = get_available_slots(
        appointment.service,
        timezone.localtime(requested_start).date(),
        exclude_appointment_id=appointment.pk,
    )
    selected_slot = next((slot for slot in options if slot[0] == requested_start), None)
    if selected_slot is None:
        return JsonResponse({'error': 'That time is unavailable. Choose another available appointment slot.'}, status=409)

    starts_at, ends_at = selected_slot
    with transaction.atomic():
        appointment.starts_at = starts_at
        appointment.ends_at = ends_at
        appointment.save(update_fields=('starts_at', 'ends_at'))
        appointment.reserved_slots.all().delete()
        interval = timedelta(minutes=settings.APPOINTMENT_SLOT_INTERVAL_MINUTES)
        slot_start = starts_at
        while slot_start < ends_at:
            AppointmentSlot.objects.create(
                appointment=appointment,
                slot_start=slot_start,
                expires_at=appointment.hold_expires_at if appointment.status == Appointment.Status.PENDING_PAYMENT else None,
            )
            slot_start += interval
    return None


@csrf_exempt
@require_POST
@_authorized
def appointment_action(request, appointment_reference):
    body, error_response = _parse_json(request)
    if error_response:
        return error_response
    action = body.get('action')
    try:
        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().select_related('service').get(
                reference=appointment_reference,
            )
            if action == 'add_note':
                notes = str(body.get('notes', ''))
                if len(notes) > 4000:
                    return JsonResponse({'error': 'Notes must be 4,000 characters or fewer.'}, status=400)
                appointment.studio_notes = notes.strip()
                appointment.save(update_fields=('studio_notes',))
            elif action == 'complete':
                if appointment.status != Appointment.Status.CONFIRMED:
                    return JsonResponse({'error': 'Only confirmed appointments can be marked completed.'}, status=409)
                appointment.status = Appointment.Status.COMPLETED
                appointment.save(update_fields=('status',))
                appointment.reserved_slots.all().delete()
            elif action == 'cancel':
                if appointment.status not in (Appointment.Status.PENDING_PAYMENT, Appointment.Status.CONFIRMED):
                    return JsonResponse({'error': 'Only active appointments can be cancelled.'}, status=409)
                if _has_pending_mpesa(appointment):
                    return JsonResponse({'error': 'An M-Pesa request is still pending. Wait for its result before cancelling.'}, status=409)
                appointment.status = Appointment.Status.CANCELLED
                appointment.save(update_fields=('status',))
                appointment.reserved_slots.all().delete()
            elif action == 'confirm':
                if appointment.status != Appointment.Status.PENDING_PAYMENT:
                    return JsonResponse({'error': 'Only appointments awaiting payment can be confirmed.'}, status=409)
                if not appointment.hold_expires_at or appointment.hold_expires_at <= timezone.now():
                    return JsonResponse({'error': 'The payment hold expired. Create a new booking before confirming.'}, status=409)
                if _has_pending_mpesa(appointment):
                    return JsonResponse({'error': 'An M-Pesa request is still pending. Wait for its result before confirming.'}, status=409)
                mpesa_total = appointment.payments.filter(status=Payment.Status.SUCCEEDED).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
                offline_total = appointment.offline_payments.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
                if mpesa_total + offline_total < appointment.deposit_amount:
                    return JsonResponse({'error': 'Verified M-Pesa and recorded offline payments must cover the deposit before confirmation.'}, status=409)
                appointment.status = Appointment.Status.CONFIRMED
                appointment.hold_expires_at = None
                appointment.save(update_fields=('status', 'hold_expires_at'))
                appointment.reserved_slots.update(expires_at=None)
            elif action == 'record_offline_payment':
                error_response = _record_offline_payment(appointment, body, request)
                if error_response:
                    return error_response
            elif action == 'reschedule':
                error_response = _reschedule(appointment, body)
                if error_response:
                    return error_response
            else:
                return JsonResponse({'error': 'Choose a supported appointment action.'}, status=400)
    except Appointment.DoesNotExist:
        return JsonResponse({'error': 'Appointment not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'error': 'That time was just booked. Refresh the schedule and choose another slot.'}, status=409)

    appointment = _appointment_queryset().get(reference=appointment_reference)
    return JsonResponse({'appointment': _serialize_appointment(appointment)})

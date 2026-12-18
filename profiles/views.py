import calendar
import json
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .availability import get_available_slots
from .deposits import calculate_deposit
from .forms import AppointmentRequestForm
from .models import Appointment, AppointmentSlot, GalleryImage, Payment, Service, SocialLink, Testimonial
from .mpesa import DarajaError, DarajaUncertainError, initiate_stk_push, normalize_phone_number, query_stk_push

def home(request):
    services = Service.objects.filter(is_active=True)
    return render(request, 'profiles/home.html', {
        'services': services,
        'gallery_images': GalleryImage.objects.filter(is_active=True)[:4],
        'inspiration_services': services.exclude(image='').order_by('display_order', 'name')[:4],
        'testimonials': Testimonial.objects.filter(is_active=True)[:2],
    })

def services(request):
    services = Service.objects.filter(is_active=True)
    return render(request, 'profiles/services.html', {'services': services})


def service_availability(request, service_id):
    service = get_object_or_404(Service, pk=service_id, is_active=True)
    selected_date = request.GET.get('date')
    if selected_date:
        try:
            day = date.fromisoformat(selected_date)
        except ValueError:
            return JsonResponse({'error': 'Use a date in YYYY-MM-DD format.'}, status=400)
        slots = get_available_slots(service, day)
        return JsonResponse({
            'date': day.isoformat(),
            'slots': [
                {'start': start.strftime('%H:%M'), 'end': end.strftime('%H:%M')}
                for start, end in slots
            ],
        })

    month_value = request.GET.get('month')
    try:
        month = date.fromisoformat(f'{month_value}-01') if month_value else timezone.localdate().replace(day=1)
    except ValueError:
        return JsonResponse({'error': 'Use a month in YYYY-MM format.'}, status=400)

    _, days_in_month = calendar.monthrange(month.year, month.month)
    days = []
    for day_number in range(1, days_in_month + 1):
        day = date(month.year, month.month, day_number)
        days.append({'date': day.isoformat(), 'available': bool(get_available_slots(service, day))})
    return JsonResponse({'month': month.strftime('%Y-%m'), 'days': days})


def appointment_request(request, service_id):
    service = get_object_or_404(Service, pk=service_id, is_active=True)
    deposit_amount, remaining_balance = calculate_deposit(service.price)
    form = AppointmentRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        booking_date = form.cleaned_data['appointment_date']
        start_time = form.cleaned_data['appointment_time']
        starts_at = timezone.make_aware(datetime.combine(booking_date, start_time))
        offered_slots = get_available_slots(service, booking_date)
        selected_slot = next((slot for slot in offered_slots if slot[0] == starts_at), None)

        if selected_slot is None:
            form.add_error(None, 'That time is no longer available. Please choose another slot.')
        else:
            starts_at, ends_at = selected_slot
            hold_expires_at = timezone.now() + timedelta(minutes=settings.APPOINTMENT_HOLD_MINUTES)
            try:
                with transaction.atomic():
                    AppointmentSlot.objects.filter(expires_at__lte=timezone.now()).delete()
                    appointment = Appointment.objects.create(
                        service=service,
                        customer_name=form.cleaned_data['customer_name'],
                        customer_phone=form.cleaned_data['mpesa_phone'],
                        customer_email=form.cleaned_data['customer_email'],
                        mpesa_phone=form.cleaned_data['mpesa_phone'],
                        service_price=service.price,
                        deposit_amount=deposit_amount,
                        remaining_balance=remaining_balance,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        status=Appointment.Status.PENDING_PAYMENT,
                        hold_expires_at=hold_expires_at,
                    )
                    interval = timedelta(minutes=settings.APPOINTMENT_SLOT_INTERVAL_MINUTES)
                    interval_seconds = int(interval.total_seconds())
                    timestamp = int(starts_at.timestamp())
                    bucket_start = datetime.fromtimestamp(
                        timestamp - timestamp % interval_seconds,
                        tz=starts_at.tzinfo,
                    )
                    while bucket_start < ends_at:
                        AppointmentSlot.objects.create(
                            appointment=appointment,
                            slot_start=bucket_start,
                            expires_at=hold_expires_at,
                        )
                        bucket_start += interval
            except IntegrityError:
                form.add_error(None, 'That time was just booked. Please choose another slot.')
            else:
                return render(request, 'profiles/booking_confirmation.html', {
                    'appointment': appointment,
                    'service': service,
                    'latest_payment': None,
                })

    return render(request, 'profiles/booking.html', {
        'service': service,
        'form': form,
        'deposit_amount': deposit_amount,
        'remaining_balance': remaining_balance,
    })


def _expire_payment_hold(appointment):
    now = timezone.now()
    Payment.objects.filter(
        appointment=appointment,
        status=Payment.Status.PENDING,
        expires_at__lte=now,
    ).update(status=Payment.Status.EXPIRED, result_description='Payment request expired.')
    if appointment.status == Appointment.Status.PENDING_PAYMENT and appointment.hold_expires_at and appointment.hold_expires_at <= now:
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=('status',))
        appointment.reserved_slots.all().delete()


@require_POST
def start_mpesa_payment(request, payment_status_token):
    appointment = get_object_or_404(Appointment, payment_status_token=payment_status_token)
    _expire_payment_hold(appointment)
    appointment.refresh_from_db()

    if appointment.status == Appointment.Status.CONFIRMED:
        return render(request, 'profiles/payment_status.html', {'appointment': appointment, 'payment': appointment.payments.filter(status=Payment.Status.SUCCEEDED).first()})
    if appointment.status != Appointment.Status.PENDING_PAYMENT or not appointment.hold_expires_at or appointment.hold_expires_at <= timezone.now():
        return render(request, 'profiles/payment_status.html', {'appointment': appointment, 'payment': appointment.payments.first(), 'expired': True})

    active_payment = appointment.payments.filter(status=Payment.Status.PENDING, expires_at__gt=timezone.now()).first()
    if active_payment:
        return render(request, 'profiles/payment_status.html', {'appointment': appointment, 'payment': active_payment})

    try:
        phone_number = normalize_phone_number(request.POST.get('mpesa_phone', appointment.mpesa_phone))
    except DarajaError as error:
        return render(request, 'profiles/payment_status.html', {
            'appointment': appointment,
            'payment_error': str(error),
            'retry_allowed': True,
        })

    try:
        payment = Payment.objects.create(
            appointment=appointment,
            amount=appointment.deposit_amount,
            phone_number=phone_number,
            expires_at=appointment.hold_expires_at,
        )
    except IntegrityError:
        active_payment = appointment.payments.filter(status=Payment.Status.PENDING).first()
        return render(request, 'profiles/payment_status.html', {'appointment': appointment, 'payment': active_payment})

    try:
        response_data = initiate_stk_push(payment)
    except DarajaUncertainError:
        payment.result_description = 'The request response timed out; do not retry until this hold expires or the studio verifies it.'
        payment.save(update_fields=('result_description', 'updated_at'))
        return render(request, 'profiles/payment_status.html', {
            'appointment': appointment,
            'payment': payment,
            'payment_error': 'Safaricom may have received the prompt, but the response timed out. Check your phone and do not retry yet.',
            'retry_allowed': False,
        })
    except (DarajaError, TimeoutError, OSError) as error:
        payment.status = Payment.Status.FAILED
        payment.result_description = str(error)[:255]
        payment.save(update_fields=('status', 'result_description', 'updated_at'))
        return render(request, 'profiles/payment_status.html', {
            'appointment': appointment,
            'payment': payment,
            'payment_error': f'We could not start the M-Pesa prompt: {error}',
            'retry_allowed': True,
        })

    payment.merchant_request_id = response_data['MerchantRequestID']
    payment.checkout_request_id = response_data['CheckoutRequestID']
    payment.result_description = response_data.get('CustomerMessage', 'M-Pesa prompt sent. Check your phone.')[:255]
    payment.save(update_fields=('merchant_request_id', 'checkout_request_id', 'result_description', 'updated_at'))
    return render(request, 'profiles/payment_status.html', {'appointment': appointment, 'payment': payment})


def payment_status(request, payment_status_token):
    appointment = get_object_or_404(Appointment, payment_status_token=payment_status_token)
    _expire_payment_hold(appointment)
    appointment.refresh_from_db()
    payment = appointment.payments.first()
    return render(request, 'profiles/payment_status.html', {
        'appointment': appointment,
        'payment': payment,
        'retry_allowed': appointment.status == Appointment.Status.PENDING_PAYMENT and not appointment.payments.filter(status=Payment.Status.PENDING).exists(),
        'expired': appointment.status == Appointment.Status.CANCELLED,
    })


@csrf_exempt
@require_POST
def mpesa_callback(request, callback_token):
    configured_token = settings.MPESA_CALLBACK_TOKEN
    if not configured_token or not secrets.compare_digest(callback_token, configured_token):
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid callback token.'}, status=403)

    try:
        callback = json.loads(request.body)
        stk_callback = callback['Body']['stkCallback']
        checkout_id = stk_callback['CheckoutRequestID']
        merchant_id = str(stk_callback['MerchantRequestID'])
        result_code = str(stk_callback['ResultCode'])
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid callback payload.'}, status=400)

    payment = Payment.objects.filter(checkout_request_id=checkout_id).select_related('appointment').first()
    if payment is None:
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Unknown checkout request.'}, status=404)
    if not payment.merchant_request_id or not secrets.compare_digest(merchant_id, payment.merchant_request_id):
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Merchant request did not match.'}, status=400)
    if payment.status == Payment.Status.SUCCEEDED:
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Callback already processed.'})
    if payment.status != Payment.Status.PENDING:
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment is no longer pending.'})

    if result_code != '0':
        payment.status = Payment.Status.FAILED
        payment.result_code = result_code[:12]
        payment.result_description = str(stk_callback.get('ResultDesc', 'M-Pesa payment failed.'))[:255]
        payment.save(update_fields=('status', 'result_code', 'result_description', 'updated_at'))
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment failure recorded.'})

    items = stk_callback.get('CallbackMetadata', {}).get('Item', [])
    metadata = {item.get('Name'): item.get('Value') for item in items if isinstance(item, dict)}
    try:
        callback_amount = Decimal(str(metadata['Amount'])).quantize(Decimal('0.01'))
        callback_phone = normalize_phone_number(str(metadata['PhoneNumber']))
        receipt = str(metadata['MpesaReceiptNumber'])
    except (KeyError, ValueError, DarajaError):
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Required payment verification details are missing.'}, status=400)

    if callback_amount != payment.amount or callback_phone != payment.phone_number or not receipt:
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Payment details did not match the request.'}, status=400)
    if Payment.objects.filter(mpesa_receipt_number=receipt).exclude(pk=payment.pk).exists():
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'M-Pesa receipt was already used.'}, status=409)

    try:
        verification = query_stk_push(checkout_id)
    except DarajaError:
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Payment verification is temporarily unavailable.'}, status=503)
    verification_code = str(verification.get('ResultCode', ''))
    if verification_code and verification_code != '0':
        payment.status = Payment.Status.FAILED
        payment.result_code = verification_code[:12]
        payment.result_description = str(verification.get('ResultDesc', 'Safaricom did not confirm payment.'))[:255]
        payment.save(update_fields=('status', 'result_code', 'result_description', 'updated_at'))
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Verified unsuccessful payment recorded.'})
    if not verification_code:
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Safaricom has not verified a successful payment.'}, status=503)

    appointment = payment.appointment
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
        if payment.status == Payment.Status.SUCCEEDED:
            return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Callback already processed.'})
        if appointment.status != Appointment.Status.PENDING_PAYMENT:
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Appointment is no longer awaiting payment.'}, status=409)
        conflicting_appointment = Appointment.objects.filter(
            starts_at__lt=appointment.ends_at,
            ends_at__gt=appointment.starts_at,
        ).exclude(pk=appointment.pk).filter(
            Q(status=Appointment.Status.CONFIRMED)
            | Q(status=Appointment.Status.PAYMENT_REVIEW)
            | Q(status=Appointment.Status.PENDING_PAYMENT, hold_expires_at__gt=timezone.now())
        ).exists()
        payment.status = Payment.Status.SUCCEEDED
        payment.mpesa_receipt_number = receipt[:30]
        payment.result_code = result_code
        payment.result_description = str(stk_callback.get('ResultDesc', 'Payment verified.'))[:255]
        payment.save(update_fields=('status', 'mpesa_receipt_number', 'result_code', 'result_description', 'updated_at'))
        if conflicting_appointment:
            appointment.status = Appointment.Status.PAYMENT_REVIEW
            appointment.save(update_fields=('status',))
        else:
            appointment.status = Appointment.Status.CONFIRMED
            appointment.hold_expires_at = None
            appointment.save(update_fields=('status', 'hold_expires_at'))
            appointment.reserved_slots.update(expires_at=None)

    if conflicting_appointment:
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment verified; appointment requires staff review.'})
    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment verified and appointment confirmed.'})

def about(request):
    return render(request, 'profiles/about.html')

def contact(request):
    return render(request, 'profiles/contact.html', {
        'social_links': SocialLink.objects.filter(is_active=True),
    })


def gallery(request):
    images = GalleryImage.objects.filter(is_active=True)
    return render(request, 'profiles/gallery.html', {
        'gallery_images': images,
        'inspiration_services': Service.objects.filter(is_active=True).exclude(image=''),
    })


def reviews(request):
    testimonials = Testimonial.objects.filter(is_active=True)
    return render(request, 'profiles/reviews.html', {'testimonials': testimonials})


def aftercare(request):
    return render(request, 'profiles/aftercare.html')


def faq(request):
    return render(request, 'profiles/faq.html')


def booking_policy(request):
    return render(request, 'profiles/booking_policy.html')

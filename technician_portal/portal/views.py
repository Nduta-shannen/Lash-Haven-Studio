from datetime import datetime, timedelta
from functools import wraps
from uuid import UUID, uuid4

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST


def technician_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return login_required(wrapped)


def _api_request(request, method, path, *, params=None, body=None):
    if not settings.TECHNICIAN_API_KEY:
        return None, 'The portal API key is not configured. Set TECHNICIAN_API_KEY in both projects.'
    try:
        response = requests.request(
            method,
            f'{settings.MAIN_SITE_API_URL}{path}',
            params=params,
            json=body,
            headers={
                'Authorization': f'Bearer {settings.TECHNICIAN_API_KEY}',
                'X-Portal-User': request.user.get_username(),
            },
            timeout=15,
        )
    except requests.RequestException:
        return None, 'Could not connect to the booking website. Check its URL and that it is running.'
    try:
        result = response.json()
    except ValueError:
        return None, 'The booking website returned an invalid response.'
    if not response.ok:
        return None, result.get('error', 'The booking website rejected the request.')
    return result, None


def _format_appointment_times(appointment):
    for field in ('starts_at', 'ends_at'):
        value = datetime.fromisoformat(appointment[field])
        if timezone.is_naive(value):
            value = timezone.make_aware(value, timezone.get_current_timezone())
        local_value = timezone.localtime(value)
        appointment[f'{field}_display'] = local_value.strftime('%a, %d %b %Y · %I:%M %p')
        appointment[f'{field}_input'] = local_value.strftime('%Y-%m-%dT%H:%M')
    for payment in appointment['mpesa_payments'] + appointment['offline_payments']:
        created_at = datetime.fromisoformat(payment['created_at'])
        if timezone.is_naive(created_at):
            created_at = timezone.make_aware(created_at, timezone.get_current_timezone())
        payment['created_at_display'] = timezone.localtime(created_at).strftime('%d %b %Y, %I:%M %p')
    return appointment


@technician_required
def dashboard(request):
    today = timezone.localdate()
    start_date = request.GET.get('start_date', today.isoformat())
    end_date = request.GET.get('end_date', (today + timedelta(days=30)).isoformat())
    result, error = _api_request(
        request,
        'GET',
        '/api/technician/appointments/',
        params={'start_date': start_date, 'end_date': end_date},
    )
    appointments = result.get('appointments', []) if result else []
    for appointment in appointments:
        _format_appointment_times(appointment)
    pending_count = sum(appointment['status'] == 'pending_payment' for appointment in appointments)
    confirmed_count = sum(appointment['status'] == 'confirmed' for appointment in appointments)
    return render(request, 'portal/dashboard.html', {
        'appointments': appointments,
        'start_date': start_date,
        'end_date': end_date,
        'pending_count': pending_count,
        'confirmed_count': confirmed_count,
        'error': error,
    })


@technician_required
def appointment_detail(request, appointment_reference):
    result, error = _api_request(
        request,
        'GET',
        f'/api/technician/appointments/{appointment_reference}/',
    )
    if error and 'not found' in error.lower():
        raise Http404('Appointment not found.')
    appointment = result.get('appointment') if result else None
    if appointment:
        _format_appointment_times(appointment)
    request_id = request.GET.get('offline_request_id', '')
    try:
        request_id = str(UUID(request_id))
    except (ValueError, TypeError, AttributeError):
        request_id = str(uuid4())
    return render(request, 'portal/appointment_detail.html', {
        'appointment': appointment,
        'error': error,
        'offline_request_id': request_id,
    })


@technician_required
@require_POST
def appointment_action(request, appointment_reference):
    action = request.POST.get('action', '')
    allowed_fields = {
        'add_note': ('notes',),
        'reschedule': ('starts_at',),
        'record_offline_payment': ('amount', 'method', 'reference', 'note', 'request_id'),
    }
    if action not in ('add_note', 'reschedule', 'record_offline_payment', 'confirm', 'complete', 'cancel'):
        messages.error(request, 'Choose a valid appointment action.')
        return redirect('appointment_detail', appointment_reference=appointment_reference)
    body = {'action': action}
    for field in allowed_fields.get(action, ()):
        body[field] = request.POST.get(field, '')

    result, error = _api_request(
        request,
        'POST',
        f'/api/technician/appointments/{appointment_reference}/action/',
        body=body,
    )
    if error:
        messages.error(request, error)
        if action == 'record_offline_payment' and body.get('request_id'):
            query = urlencode({'offline_request_id': body['request_id']})
            return redirect(f'{reverse("appointment_detail", args=[appointment_reference])}?{query}')
        return redirect('appointment_detail', appointment_reference=appointment_reference)
    success_messages = {
        'add_note': 'Studio note saved.',
        'reschedule': 'Appointment rescheduled.',
        'record_offline_payment': 'Offline payment recorded. M-Pesa records were not changed.',
        'confirm': 'Appointment confirmed.',
        'complete': 'Appointment marked completed.',
        'cancel': 'Appointment cancelled. Existing payment records were preserved; no refund was made.',
    }
    messages.success(request, success_messages[action])
    return redirect('appointment_detail', appointment_reference=appointment_reference)

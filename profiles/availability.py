from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import Appointment


def get_available_slots(service, day, exclude_appointment_id=None):
    now = timezone.now()
    if day < timezone.localdate() or day.weekday() not in settings.APPOINTMENT_WORKING_WEEKDAYS:
        return []

    opens_at = time.fromisoformat(settings.APPOINTMENT_OPEN_TIME)
    closes_at = time.fromisoformat(settings.APPOINTMENT_CLOSE_TIME)
    duration = timedelta(minutes=service.duration_minutes)
    interval = duration
    day_start = timezone.make_aware(datetime.combine(day, opens_at))
    day_end = timezone.make_aware(datetime.combine(day, closes_at))

    booked_appointments = Appointment.objects.filter(starts_at__lt=day_end, ends_at__gt=day_start)
    if exclude_appointment_id is not None:
        booked_appointments = booked_appointments.exclude(pk=exclude_appointment_id)
    appointments = list(
        booked_appointments
        .filter(
            Q(status=Appointment.Status.CONFIRMED)
            | Q(status=Appointment.Status.PENDING_PAYMENT, hold_expires_at__gt=now)
        )
        .values_list('starts_at', 'ends_at')
    )

    available = []
    slot_start = day_start
    while slot_start + duration <= day_end:
        slot_end = slot_start + duration
        overlaps = any(slot_start < booked_end and slot_end > booked_start for booked_start, booked_end in appointments)
        if slot_start > now and not overlaps:
            available.append((slot_start, slot_end))
        slot_start += interval
    return available
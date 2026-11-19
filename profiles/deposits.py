from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings


def calculate_deposit(service_price):
    price = Decimal(service_price)
    percentage = Decimal(str(settings.APPOINTMENT_DEPOSIT_PERCENT)) / Decimal('100')
    minimum = Decimal(str(settings.APPOINTMENT_DEPOSIT_MINIMUM_KES))
    deposit = (price * percentage).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    deposit = min(price, max(deposit, minimum))
    remaining = price - deposit
    return deposit.quantize(Decimal('0.01')), remaining.quantize(Decimal('0.01'))
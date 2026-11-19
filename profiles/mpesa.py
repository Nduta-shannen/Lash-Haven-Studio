import base64
import re
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.utils import timezone


class DarajaError(Exception):
    pass


class DarajaUncertainError(DarajaError):
    pass


def normalize_phone_number(value):
    digits = re.sub(r'\D', '', value)
    if digits.startswith('0'):
        digits = f'254{digits[1:]}'
    elif digits.startswith('7') or digits.startswith('1'):
        digits = f'254{digits}'
    if not re.fullmatch(r'254[17]\d{8}', digits):
        raise DarajaError('Enter a valid Kenyan M-Pesa mobile number.')
    return digits


def _validate_configuration():
    required = {
        'MPESA_CONSUMER_KEY': settings.MPESA_CONSUMER_KEY,
        'MPESA_CONSUMER_SECRET': settings.MPESA_CONSUMER_SECRET,
        'MPESA_SHORTCODE': settings.MPESA_SHORTCODE,
        'MPESA_PASSKEY': settings.MPESA_PASSKEY,
        'MPESA_CALLBACK_URL': settings.MPESA_CALLBACK_URL,
        'MPESA_CALLBACK_TOKEN': settings.MPESA_CALLBACK_TOKEN,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise DarajaError(f'Missing sandbox configuration: {", ".join(missing)}.')

    callback = urlsplit(settings.MPESA_CALLBACK_URL)
    if callback.scheme != 'https' or not callback.hostname:
        raise DarajaError('MPESA_CALLBACK_URL must be a public HTTPS URL.')
    if settings.MPESA_CALLBACK_TOKEN not in callback.path:
        raise DarajaError('The callback URL must include the configured callback token.')


def _access_token():
    try:
        response = requests.get(
            f'{settings.MPESA_BASE_URL}/oauth/v1/generate',
            params={'grant_type': 'client_credentials'},
            auth=(settings.MPESA_CONSUMER_KEY, settings.MPESA_CONSUMER_SECRET),
            timeout=15,
        )
    except requests.RequestException as error:
        raise DarajaError('Could not connect to Safaricom sandbox. Please retry.') from error
    if response.status_code != 200:
        raise DarajaError('Safaricom sandbox authentication failed. Check the sandbox credentials.')
    try:
        return response.json()['access_token']
    except (ValueError, KeyError) as error:
        raise DarajaError('Safaricom returned an invalid authentication response.') from error


def initiate_stk_push(payment):
    _validate_configuration()
    phone_number = normalize_phone_number(payment.phone_number)
    timestamp = timezone.localtime().strftime('%Y%m%d%H%M%S')
    shortcode = settings.MPESA_SHORTCODE
    password = base64.b64encode(
        f'{shortcode}{settings.MPESA_PASSKEY}{timestamp}'.encode('utf-8')
    ).decode('ascii')
    payload = {
        'BusinessShortCode': shortcode,
        'Password': password,
        'Timestamp': timestamp,
        'TransactionType': settings.MPESA_TRANSACTION_TYPE,
        'Amount': int(payment.amount),
        'PartyA': phone_number,
        'PartyB': shortcode,
        'PhoneNumber': phone_number,
        'CallBackURL': settings.MPESA_CALLBACK_URL,
        'AccountReference': f'LH{payment.appointment.reference.hex[:10]}',
        'TransactionDesc': 'Lash deposit',
    }
    try:
        response = requests.post(
            f'{settings.MPESA_BASE_URL}/mpesa/stkpush/v1/processrequest',
            json=payload,
            headers={'Authorization': f'Bearer {_access_token()}'},
            timeout=25,
        )
    except requests.RequestException as error:
        raise DarajaUncertainError('Safaricom may have received the request, but the response timed out.') from error
    try:
        data = response.json()
    except ValueError as error:
        raise DarajaError('Safaricom returned an invalid STK Push response.') from error

    if response.status_code != 200 or data.get('ResponseCode') != '0':
        message = data.get('errorMessage') or data.get('ResponseDescription') or 'The STK Push request was rejected.'
        raise DarajaError(message)
    if not data.get('CheckoutRequestID') or not data.get('MerchantRequestID'):
        raise DarajaError('Safaricom did not return checkout request identifiers.')
    return data


def query_stk_push(checkout_request_id):
    _validate_configuration()
    timestamp = timezone.localtime().strftime('%Y%m%d%H%M%S')
    shortcode = settings.MPESA_SHORTCODE
    password = base64.b64encode(
        f'{shortcode}{settings.MPESA_PASSKEY}{timestamp}'.encode('utf-8')
    ).decode('ascii')
    try:
        response = requests.post(
            f'{settings.MPESA_BASE_URL}/mpesa/stkpushquery/v1/query',
            json={
                'BusinessShortCode': shortcode,
                'Password': password,
                'Timestamp': timestamp,
                'CheckoutRequestID': checkout_request_id,
            },
            headers={'Authorization': f'Bearer {_access_token()}'},
            timeout=20,
        )
    except requests.RequestException as error:
        raise DarajaError('Could not verify the M-Pesa payment with Safaricom.') from error
    try:
        data = response.json()
    except ValueError as error:
        raise DarajaError('Safaricom returned an invalid payment verification response.') from error
    if response.status_code != 200 or data.get('ResponseCode') != '0':
        raise DarajaError('Safaricom could not verify this payment request yet.')
    return data
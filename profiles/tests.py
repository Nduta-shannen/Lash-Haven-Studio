import json
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from .availability import get_available_slots
from .deposits import calculate_deposit
from .models import Appointment, AppointmentSlot, Payment, Profile, Service
from .mpesa import DarajaUncertainError


class ProfileModelTest(TestCase):

    def setUp(self):
        self.profile = Profile.objects.create(
            full_name="Mary Nduta",
            email="mary@gmail.com",
            phone_number="0712345678"
        )

    def test_profile_str(self):
        self.assertEqual(str(self.profile), "Mary Nduta")

    def test_default_bio(self):
        self.assertEqual(self.profile.bio, "")

    def test_has_phone_number(self):
        self.assertTrue(self.profile.has_phone_number())


@override_settings(ALLOWED_HOSTS=['localhost'])
class ServiceCatalogTest(TestCase):

    def test_service_string_and_defaults(self):
        service = Service.objects.create(
            name='Test Classic Set',
            description='A soft, natural lash set.',
            price='2500.00',
            duration_minutes=90,
        )

        self.assertEqual(str(service), 'Test Classic Set')
        self.assertTrue(service.is_active)
        self.assertTrue(service.price_is_sample)

    def test_service_page_displays_database_catalog_and_sample_label(self):
        Service.objects.create(
            name='Test Wispy Set',
            description='An airy textured set.',
            price='3500.00',
            duration_minutes=120,
        )

        response = self.client.get(reverse('services'), HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test Wispy Set')
        self.assertContains(response, 'KES 3500')
        self.assertContains(response, 'Sample price')


@override_settings(ALLOWED_HOSTS=['localhost'])
class AppointmentAvailabilityTest(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name='Test Cat Eye',
            description='A test lash set.',
            price='3000.00',
            duration_minutes=30,
        )
        self.booking_day = timezone.localdate() + timedelta(days=1)
        while self.booking_day.weekday() == 6:
            self.booking_day += timedelta(days=1)

    def test_available_slots_use_service_duration_and_remove_overlaps(self):
        slots = get_available_slots(self.service, self.booking_day)
        self.assertEqual(slots[0][0].strftime('%H:%M'), '08:00')
        self.assertEqual(slots[0][1].strftime('%H:%M'), '08:30')
        self.assertEqual(slots[1][0].strftime('%H:%M'), '08:30')
        self.assertEqual(slots[1][1].strftime('%H:%M'), '09:00')

        first_start, _ = slots[0]
        Appointment.objects.create(
            service=self.service,
            customer_name='Existing Client',
            customer_phone='0712345678',
            customer_email='client@example.com',
            mpesa_phone='0712345678',
            starts_at=first_start,
            ends_at=first_start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
        )

        remaining_starts = [start.strftime('%H:%M') for start, _ in get_available_slots(self.service, self.booking_day)]
        self.assertNotIn('08:00', remaining_starts)
        self.assertNotIn('08:15', remaining_starts)
        self.assertIn('08:30', remaining_starts)

    def test_booking_request_creates_temporary_slot_reservations(self):
        response = self.client.post(
            reverse('appointment_request', args=[self.service.id]),
            {
                'appointment_date': self.booking_day.isoformat(),
                'appointment_time': '08:00',
                'customer_name': 'New Client',
                'customer_phone': '0712345678',
                'customer_email': 'new@example.com',
                'mpesa_phone': '0712345678',
            },
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'profiles/booking_confirmation.html')
        appointment = Appointment.objects.get(customer_email='new@example.com')
        self.assertEqual(appointment.status, Appointment.Status.PENDING_PAYMENT)
        self.assertEqual(appointment.service_price, Decimal('3000.00'))
        self.assertEqual(appointment.deposit_amount, Decimal('600.00'))
        self.assertEqual(appointment.remaining_balance, Decimal('2400.00'))
        self.assertEqual(AppointmentSlot.objects.filter(appointment=appointment).count(), 2)
        available_starts = [start.strftime('%H:%M') for start, _ in get_available_slots(self.service, self.booking_day)]
        self.assertNotIn('08:00', available_starts)
        self.assertIn('08:30', available_starts)

    def test_closed_sunday_has_no_available_slots(self):
        sunday = self.booking_day
        while sunday.weekday() != 6:
            sunday += timedelta(days=1)
        self.assertEqual(get_available_slots(self.service, sunday), [])

    def test_overlapping_appointments_cannot_claim_same_aligned_slot(self):
        appointment_start = timezone.make_aware(datetime.combine(
            self.booking_day,
            datetime.min.time().replace(hour=8),
        ))
        first_appointment = Appointment.objects.create(
            service=self.service,
            customer_name='First Client',
            customer_phone='0712345678',
            customer_email='first@example.com',
            mpesa_phone='0712345678',
            service_price=Decimal('3000.00'),
            deposit_amount=Decimal('600.00'),
            remaining_balance=Decimal('2400.00'),
            starts_at=appointment_start,
            ends_at=appointment_start + timedelta(minutes=30),
            status=Appointment.Status.PENDING_PAYMENT,
            hold_expires_at=timezone.now() + timedelta(minutes=15),
        )
        AppointmentSlot.objects.create(
            appointment=first_appointment,
            slot_start=appointment_start + timedelta(minutes=15),
            expires_at=first_appointment.hold_expires_at,
        )
        overlapping_appointment = Appointment.objects.create(
            service=self.service,
            customer_name='Overlapping Client',
            customer_phone='0711111111',
            customer_email='overlap@example.com',
            mpesa_phone='0711111111',
            service_price=Decimal('3000.00'),
            deposit_amount=Decimal('600.00'),
            remaining_balance=Decimal('2400.00'),
            starts_at=self.appointment_start_at_eight_twenty(),
            ends_at=self.appointment_start_at_eight_twenty() + timedelta(minutes=20),
            status=Appointment.Status.PENDING_PAYMENT,
            hold_expires_at=timezone.now() + timedelta(minutes=15),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AppointmentSlot.objects.create(
                    appointment=overlapping_appointment,
                    slot_start=self.appointment_start_at_eight_twenty().replace(minute=15),
                    expires_at=overlapping_appointment.hold_expires_at,
                )

    def appointment_start_at_eight_twenty(self):
        return timezone.make_aware(datetime.combine(
            self.booking_day,
            datetime.min.time().replace(hour=8, minute=20),
        ))


class DepositCalculationTest(TestCase):

    def test_deposit_is_twenty_percent_for_regular_service_price(self):
        self.assertEqual(calculate_deposit('1000.00'), (Decimal('200.00'), Decimal('800.00')))

    def test_minimum_deposit_is_capped_at_service_price(self):
        self.assertEqual(calculate_deposit('200.00'), (Decimal('100.00'), Decimal('100.00')))
        self.assertEqual(calculate_deposit('50.00'), (Decimal('50.00'), Decimal('0.00')))


@override_settings(
    ALLOWED_HOSTS=['localhost'],
    MPESA_CALLBACK_TOKEN='test-callback-secret',
)
class MpesaPaymentFlowTest(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name='Payment Test Set',
            description='Payment flow test service.',
            price='1000.00',
            duration_minutes=30,
        )
        booking_day = timezone.localdate() + timedelta(days=1)
        while booking_day.weekday() == 6:
            booking_day += timedelta(days=1)
        start = timezone.make_aware(datetime.combine(booking_day, datetime.min.time().replace(hour=8)))
        self.appointment = Appointment.objects.create(
            service=self.service,
            customer_name='Payment Customer',
            customer_phone='0712345678',
            customer_email='pay@example.com',
            mpesa_phone='0712345678',
            service_price=Decimal('1000.00'),
            deposit_amount=Decimal('200.00'),
            remaining_balance=Decimal('800.00'),
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            status=Appointment.Status.PENDING_PAYMENT,
            hold_expires_at=timezone.now() + timedelta(minutes=15),
        )
        self.slot = AppointmentSlot.objects.create(
            appointment=self.appointment,
            slot_start=start,
            expires_at=self.appointment.hold_expires_at,
        )

    def make_callback(self, amount=200, checkout_id='ws_CO_test_123'):
        return {
            'Body': {
                'stkCallback': {
                    'MerchantRequestID': 'mr_test_123',
                    'CheckoutRequestID': checkout_id,
                    'ResultCode': 0,
                    'ResultDesc': 'The service request is processed successfully.',
                    'CallbackMetadata': {
                        'Item': [
                            {'Name': 'Amount', 'Value': amount},
                            {'Name': 'MpesaReceiptNumber', 'Value': 'QWE123TEST'},
                            {'Name': 'PhoneNumber', 'Value': 254712345678},
                        ],
                    },
                },
            },
        }

    def make_payment(self):
        return Payment.objects.create(
            appointment=self.appointment,
            amount=Decimal('200.00'),
            phone_number='254712345678',
            checkout_request_id='ws_CO_test_123',
            merchant_request_id='mr_test_123',
            expires_at=self.appointment.hold_expires_at,
        )

    @patch('profiles.views.query_stk_push', return_value={'ResponseCode': '0', 'ResultCode': '0'})
    def test_verified_callback_confirms_appointment(self, query_mock):
        payment = self.make_payment()
        response = self.client.post(
            reverse('mpesa_callback', args=['test-callback-secret']),
            data=json.dumps(self.make_callback()),
            content_type='application/json',
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        query_mock.assert_called_once_with(payment.checkout_request_id)
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(payment.mpesa_receipt_number, 'QWE123TEST')
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)
        self.assertIsNone(self.slot.expires_at)

    @patch('profiles.views.query_stk_push')
    def test_callback_rejects_mismatched_amount_without_confirmation(self, query_mock):
        self.make_payment()
        response = self.client.post(
            reverse('mpesa_callback', args=['test-callback-secret']),
            data=json.dumps(self.make_callback(amount=199)),
            content_type='application/json',
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 400)
        query_mock.assert_not_called()
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING_PAYMENT)

    @patch('profiles.views.query_stk_push', return_value={'ResponseCode': '0', 'ResultCode': '0'})
    def test_successful_callback_is_idempotent(self, query_mock):
        payment = self.make_payment()
        callback_url = reverse('mpesa_callback', args=['test-callback-secret'])
        payload = json.dumps(self.make_callback())
        self.client.post(callback_url, data=payload, content_type='application/json', HTTP_HOST='localhost')
        response = self.client.post(callback_url, data=payload, content_type='application/json', HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Payment.objects.filter(appointment=self.appointment, status=Payment.Status.SUCCEEDED).count(), 1)
        query_mock.assert_called_once_with(payment.checkout_request_id)

    @patch('profiles.views.initiate_stk_push', return_value={
        'ResponseCode': '0',
        'MerchantRequestID': 'mr_new',
        'CheckoutRequestID': 'ws_CO_new',
        'CustomerMessage': 'Prompt sent',
    })
    def test_start_payment_stores_checkout_identifiers(self, initiate_mock):
        response = self.client.post(
            reverse('start_mpesa_payment', args=[self.appointment.payment_status_token]),
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        payment = Payment.objects.get(appointment=self.appointment)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.checkout_request_id, 'ws_CO_new')
        self.assertEqual(payment.merchant_request_id, 'mr_new')
        initiate_mock.assert_called_once()

    @patch('profiles.views.initiate_stk_push', side_effect=DarajaUncertainError('timeout'))
    def test_uncertain_stk_timeout_keeps_payment_pending_without_retry(self, initiate_mock):
        response = self.client.post(
            reverse('start_mpesa_payment', args=[self.appointment.payment_status_token]),
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        payment = Payment.objects.get(appointment=self.appointment)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertContains(response, 'do not retry yet')
        initiate_mock.assert_called_once()

    def test_missing_sandbox_configuration_fails_safely_and_allows_retry(self):
        with override_settings(
            MPESA_CONSUMER_KEY='',
            MPESA_CONSUMER_SECRET='',
            MPESA_SHORTCODE='',
            MPESA_PASSKEY='',
            MPESA_CALLBACK_URL='',
            MPESA_CALLBACK_TOKEN='',
        ):
            response = self.client.post(
                reverse('start_mpesa_payment', args=[self.appointment.payment_status_token]),
                HTTP_HOST='localhost',
            )

        self.assertEqual(response.status_code, 200)
        payment = Payment.objects.get(appointment=self.appointment)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertContains(response, 'sandbox setup')

    def test_callback_rejects_wrong_secret_token(self):
        self.make_payment()
        response = self.client.post(
            reverse('mpesa_callback', args=['wrong-secret']),
            data=json.dumps(self.make_callback()),
            content_type='application/json',
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 403)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING_PAYMENT)

    @patch('profiles.views.query_stk_push')
    def test_failed_safaricom_result_does_not_confirm_appointment(self, query_mock):
        payment = self.make_payment()
        callback = self.make_callback()
        callback['Body']['stkCallback']['ResultCode'] = 1
        callback['Body']['stkCallback']['ResultDesc'] = 'The user cancelled the request.'
        response = self.client.post(
            reverse('mpesa_callback', args=['test-callback-secret']),
            data=json.dumps(callback),
            content_type='application/json',
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        query_mock.assert_not_called()
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING_PAYMENT)

    @patch('profiles.views.query_stk_push', return_value={'ResponseCode': '0', 'ResultCode': '0'})
    def test_verified_payment_with_rebooked_slot_requires_staff_review(self, query_mock):
        payment = self.make_payment()
        conflicting_start = self.appointment.starts_at + timedelta(minutes=15)
        Appointment.objects.create(
            service=self.service,
            customer_name='Another Client',
            customer_phone='0711111111',
            customer_email='other@example.com',
            mpesa_phone='0711111111',
            service_price=Decimal('1000.00'),
            deposit_amount=Decimal('200.00'),
            remaining_balance=Decimal('800.00'),
            starts_at=conflicting_start,
            ends_at=conflicting_start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
        )

        response = self.client.post(
            reverse('mpesa_callback', args=['test-callback-secret']),
            data=json.dumps(self.make_callback()),
            content_type='application/json',
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        query_mock.assert_called_once_with(payment.checkout_request_id)
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.appointment.status, Appointment.Status.PAYMENT_REVIEW)
import json
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.test import RequestFactory
from .availability import get_available_slots
from .admin import ServiceAdmin
from .deposits import calculate_deposit
from .models import Appointment, AppointmentSlot, GalleryImage, OfflinePayment, Payment, Profile, Service, SocialLink, Testimonial
from .mpesa import DarajaUncertainError
from .middleware import ExceptionLoggingMiddleware


class ExceptionLoggingMiddlewareTest(TestCase):

    def test_logs_unhandled_exception_without_request_payload(self):
        request = RequestFactory().post(
            '/admin/profiles/service/1/change/',
            {'api_secret': 'must-not-be-logged'},
        )
        exception = RuntimeError('Cloudinary upload failed')

        with self.assertLogs('django.request', level='ERROR') as captured:
            middleware = ExceptionLoggingMiddleware(lambda current_request: None)
            response = middleware.process_exception(request, exception)

        self.assertIsNone(response)
        self.assertTrue(any('Unhandled exception for POST' in line for line in captured.output))
        self.assertFalse(any('must-not-be-logged' in line for line in captured.output))


class ServiceAdminImageLoggingTest(TestCase):

    def test_service_save_failure_is_logged_and_reraised(self):
        model_admin = ServiceAdmin(Service, admin.site)
        request = RequestFactory().post('/admin/profiles/service/add/')
        service = Service(name='Classic lashes')

        with patch('django.contrib.admin.ModelAdmin.save_model', side_effect=RuntimeError('storage unavailable')):
            with self.assertLogs('django.request', level='ERROR') as captured:
                with self.assertRaisesRegex(RuntimeError, 'storage unavailable'):
                    model_admin.save_model(request, service, None, False)

        self.assertIn('Failed to save service or upload its image', captured.output[0])


class AdminRecoveryViewTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='studio-admin',
            email='admin@example.com',
            password='old-password',
            is_staff=True,
        )
        self.url = reverse('admin_recovery')

    @override_settings(ADMIN_RECOVERY_TOKEN='', ADMIN_RECOVERY_USERNAME='studio-admin')
    def test_recovery_page_is_disabled_without_token(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    @override_settings(
        ADMIN_RECOVERY_TOKEN='test-recovery-token-that-is-private',
        ADMIN_RECOVERY_USERNAME='studio-admin',
    )
    def test_valid_recovery_token_resets_configured_superuser_password(self):
        response = self.client.post(self.url, {
            'recovery_token': 'test-recovery-token-that-is-private',
            'new_password': 'New-Private-Password-984!',
            'confirm_password': 'New-Private-Password-984!',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Admin access updated')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('New-Private-Password-984!'))

        second_response = self.client.get(self.url)
        self.assertEqual(second_response.status_code, 404)

    @override_settings(
        ADMIN_RECOVERY_TOKEN='test-recovery-token-that-is-private',
        ADMIN_RECOVERY_USERNAME='studio-admin',
    )
    def test_invalid_recovery_token_does_not_change_password(self):
        response = self.client.post(self.url, {
            'recovery_token': 'incorrect-token',
            'new_password': 'New-Private-Password-984!',
            'confirm_password': 'New-Private-Password-984!',
        })

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('old-password'))

    @override_settings(
        ADMIN_RECOVERY_TOKEN='test-recovery-token-that-is-private',
        ADMIN_RECOVERY_USERNAME='studio-admin',
    )
    def test_valid_recovery_token_creates_superuser_when_account_is_missing(self):
        self.user.delete()

        response = self.client.post(self.url, {
            'recovery_token': 'test-recovery-token-that-is-private',
            'new_password': 'New-Private-Password-984!',
            'confirm_password': 'New-Private-Password-984!',
        })

        self.assertEqual(response.status_code, 200)
        user = get_user_model().objects.get(username='studio-admin')
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password('New-Private-Password-984!'))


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
class StudioContentPagesTest(TestCase):

    def test_quick_navigation_shows_all_studio_pages(self):
        response = self.client.get(reverse('home'), HTTP_HOST='localhost')

        self.assertContains(response, 'aria-label="Explore Lash Haven"')
        for label in ('Our story', 'Gallery', 'Reviews', 'Aftercare', 'FAQs', 'Booking policy', 'Get in touch'):
            with self.subTest(label=label):
                self.assertContains(response, label)

    def test_gallery_reviews_guides_and_contact_render(self):
        pages = (
            ('home', 'Photos will appear here when service or gallery images are added'),
            ('gallery', 'Our gallery is'),
            ('reviews', 'Shared with'),
            ('aftercare', 'Clean gently'),
            ('faq', 'How do I choose a lash style?'),
            ('booking_policy', 'your deposit may be transferred once'),
            ('contact', 'Thika, Kenya'),
        )

        for page_name, expected_text in pages:
            with self.subTest(page=page_name):
                response = self.client.get(reverse(page_name), HTTP_HOST='localhost')
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_text)

    def test_reviews_page_shows_empty_state_without_real_reviews(self):
        response = self.client.get(reverse('reviews'), HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Client reviews')
        self.assertNotContains(response, 'NOT A REAL CUSTOMER REVIEW')

    def test_gallery_and_reviews_only_show_active_content(self):
        GalleryImage.objects.create(
            image='gallery/classic.jpg',
            alt_text='Classic lash set',
            caption='Soft and natural',
        )
        GalleryImage.objects.create(
            image='gallery/hidden.jpg',
            alt_text='Unpublished lash set',
            is_active=False,
        )
        Testimonial.objects.create(
            client_name='A happy client',
            quote='I love my natural-looking set.',
        )
        Testimonial.objects.create(
            client_name='Unpublished client',
            quote='This review is not ready to share.',
            is_active=False,
        )

        gallery_response = self.client.get(reverse('gallery'), HTTP_HOST='localhost')
        reviews_response = self.client.get(reverse('reviews'), HTTP_HOST='localhost')

        self.assertContains(gallery_response, 'Soft and natural')
        self.assertNotContains(gallery_response, 'Unpublished lash set')
        self.assertContains(reviews_response, 'I love my natural-looking set.')
        self.assertNotContains(reviews_response, 'This review is not ready to share.')

    def test_gallery_uses_service_photos_as_labeled_style_inspiration(self):
        Service.objects.create(
            name='Inspiration Classic',
            description='A soft natural style.',
            price='2500.00',
            duration_minutes=90,
            image='services/classic-inspiration.jpg',
        )

        response = self.client.get(reverse('gallery'), HTTP_HOST='localhost')

        self.assertContains(response, '/media/services/classic-inspiration.jpg')
        self.assertContains(response, 'Style inspiration, not a client result')
        self.assertContains(response, 'not photographs of Lash Haven clients')

    def test_contact_displays_only_configured_social_links(self):
        SocialLink.objects.create(name='Instagram', url='https://instagram.com/lashhaven')

        response = self.client.get(reverse('contact'), HTTP_HOST='localhost')

        self.assertContains(response, 'Instagram')
        self.assertContains(response, 'https://instagram.com/lashhaven')


@override_settings(ALLOWED_HOSTS=['localhost'])
class AppointmentAdminScheduleTest(TestCase):

    def test_appointments_are_listed_in_time_order_with_schedule_details(self):
        service = Service.objects.create(
            name='Schedule Classic Set',
            description='A soft, natural lash set.',
            price='2500.00',
            duration_minutes=90,
        )
        day = timezone.localdate() + timedelta(days=1)
        first_start = timezone.make_aware(datetime.combine(day, datetime.min.time().replace(hour=9)))
        first_appointment = Appointment.objects.create(
            service=service,
            customer_name='Earlier Client',
            customer_phone='0712345678',
            customer_email='earlier@example.com',
            mpesa_phone='0712345678',
            service_price='2500.00',
            deposit_amount='500.00',
            remaining_balance='2000.00',
            starts_at=first_start,
            ends_at=first_start + timedelta(minutes=90),
            status=Appointment.Status.CONFIRMED,
        )
        Appointment.objects.create(
            service=service,
            customer_name='Later Client',
            customer_phone='0711111111',
            customer_email='later@example.com',
            mpesa_phone='0711111111',
            service_price='2500.00',
            deposit_amount='500.00',
            remaining_balance='2000.00',
            starts_at=first_start + timedelta(hours=2),
            ends_at=first_start + timedelta(hours=3, minutes=30),
        )
        get_user_model().objects.create_superuser(
            username='schedule-admin',
            email='admin@example.com',
            password='test-password',
        )
        self.client.force_login(get_user_model().objects.get(username='schedule-admin'))

        response = self.client.get(reverse('admin:profiles_appointment_changelist'), HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Earlier Client')
        self.assertContains(response, 'Later Client')
        self.assertContains(response, '0712345678')
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'Not started')
        self.assertLess(
            response.content.index(b'Earlier Client'),
            response.content.index(b'Later Client'),
        )


@override_settings(ALLOWED_HOSTS=['localhost'], TECHNICIAN_API_KEY='test-technician-api-key')
class TechnicianApiTest(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name='API Classic Set',
            description='A soft, natural lash set.',
            price='1000.00',
            duration_minutes=30,
        )
        day = timezone.localdate() + timedelta(days=1)
        while day.weekday() == 6:
            day += timedelta(days=1)
        self.starts_at = timezone.make_aware(datetime.combine(day, datetime.min.time().replace(hour=8)))
        self.appointment = Appointment.objects.create(
            service=self.service,
            customer_name='API Test Client',
            customer_phone='0712345678',
            customer_email='api-client@example.com',
            mpesa_phone='0712345678',
            service_price='1000.00',
            deposit_amount='200.00',
            remaining_balance='800.00',
            starts_at=self.starts_at,
            ends_at=self.starts_at + timedelta(minutes=30),
            status=Appointment.Status.PENDING_PAYMENT,
            hold_expires_at=timezone.now() + timedelta(minutes=15),
        )
        self.list_url = reverse('technician_appointment_list')
        self.action_url = reverse('technician_appointment_action', args=[self.appointment.reference])
        self.headers = {
            'HTTP_AUTHORIZATION': 'Bearer test-technician-api-key',
            'HTTP_X_PORTAL_USER': 'lash-technician',
        }

    def post_action(self, data):
        return self.client.post(
            self.action_url,
            data=json.dumps(data),
            content_type='application/json',
            HTTP_HOST='localhost',
            **self.headers,
        )

    def test_api_requires_configured_bearer_key(self):
        response = self.client.get(self.list_url, HTTP_HOST='localhost')
        self.assertEqual(response.status_code, 401)

        with override_settings(TECHNICIAN_API_KEY=''):
            response = self.client.get(self.list_url, **self.headers, HTTP_HOST='localhost')
        self.assertEqual(response.status_code, 503)

    def test_schedule_returns_matching_appointments_and_payment_details(self):
        response = self.client.get(
            self.list_url,
            {'start_date': self.starts_at.date().isoformat(), 'end_date': self.starts_at.date().isoformat()},
            HTTP_HOST='localhost',
            **self.headers,
        )

        self.assertEqual(response.status_code, 200)
        item = response.json()['appointments'][0]
        self.assertEqual(item['customer_name'], 'API Test Client')
        self.assertEqual(item['status'], Appointment.Status.PENDING_PAYMENT)
        self.assertEqual(item['balance_due'], '1000.00')

    def test_offline_payment_is_idempotent_and_requires_separate_confirmation(self):
        request_id = 'e56c8072-07af-4e15-8d35-c7f005908dfa'
        data = {
            'action': 'record_offline_payment',
            'amount': '200.00',
            'method': OfflinePayment.Method.CASH,
            'request_id': request_id,
            'reference': '',
            'note': 'Deposit received in studio',
        }

        first_response = self.post_action(data)
        second_response = self.post_action(data)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(OfflinePayment.objects.filter(appointment=self.appointment).count(), 1)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING_PAYMENT)

        confirm_response = self.post_action({'action': 'confirm'})

        self.assertEqual(confirm_response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)

    def test_offline_payment_cannot_exceed_outstanding_balance(self):
        response = self.post_action({
            'action': 'record_offline_payment',
            'amount': '1000.01',
            'method': OfflinePayment.Method.CASH,
            'request_id': 'f8a89b23-7e85-416c-a332-c5131fb2c2d7',
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(OfflinePayment.objects.count(), 0)

    def test_reschedule_uses_available_slots(self):
        requested_start = self.starts_at + timedelta(minutes=30)

        response = self.post_action({
            'action': 'reschedule',
            'starts_at': requested_start.strftime('%Y-%m-%dT%H:%M'),
        })

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.starts_at, requested_start)

    def test_cannot_cancel_while_mpesa_request_is_pending(self):
        Payment.objects.create(
            appointment=self.appointment,
            amount='200.00',
            phone_number='254712345678',
            status=Payment.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        response = self.post_action({'action': 'cancel'})

        self.assertEqual(response.status_code, 409)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING_PAYMENT)

    def test_cannot_record_offline_payment_while_mpesa_is_pending(self):
        Payment.objects.create(
            appointment=self.appointment,
            amount='200.00',
            phone_number='254712345678',
            status=Payment.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        response = self.post_action({
            'action': 'record_offline_payment',
            'amount': '200.00',
            'method': OfflinePayment.Method.CASH,
            'request_id': '7904b722-9444-4d08-9ab4-b4b345db7986',
        })

        self.assertEqual(response.status_code, 409)
        self.assertEqual(OfflinePayment.objects.count(), 0)

    def test_reschedule_rejects_a_slot_taken_by_another_appointment(self):
        occupied_start = self.starts_at + timedelta(minutes=30)
        Appointment.objects.create(
            service=self.service,
            customer_name='Already Booked',
            customer_phone='0711111111',
            customer_email='booked@example.com',
            mpesa_phone='0711111111',
            service_price='1000.00',
            deposit_amount='200.00',
            remaining_balance='800.00',
            starts_at=occupied_start,
            ends_at=occupied_start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
        )

        response = self.post_action({
            'action': 'reschedule',
            'starts_at': occupied_start.strftime('%Y-%m-%dT%H:%M'),
        })

        self.assertEqual(response.status_code, 409)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.starts_at, self.starts_at)

    def test_studio_notes_are_private_appointment_data(self):
        response = self.post_action({'action': 'add_note', 'notes': 'Prefers a natural look.'})

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.studio_notes, 'Prefers a natural look.')

    def test_confirmed_appointment_can_be_marked_completed(self):
        self.appointment.status = Appointment.Status.CONFIRMED
        self.appointment.save(update_fields=('status',))
        AppointmentSlot.objects.create(
            appointment=self.appointment,
            slot_start=self.starts_at,
        )

        response = self.post_action({'action': 'complete'})

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.COMPLETED)
        self.assertFalse(self.appointment.reserved_slots.exists())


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
                'customer_email': 'new@example.com',
                'mpesa_phone': '0712345678',
                'policy_acknowledged': 'on',
            },
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'profiles/booking_confirmation.html')
        appointment = Appointment.objects.get(customer_email='new@example.com')
        self.assertEqual(appointment.status, Appointment.Status.PENDING_PAYMENT)
        self.assertEqual(appointment.customer_phone, '254712345678')
        self.assertEqual(appointment.mpesa_phone, '254712345678')
        self.assertEqual(appointment.service_price, Decimal('3000.00'))
        self.assertEqual(appointment.deposit_amount, Decimal('600.00'))
        self.assertEqual(appointment.remaining_balance, Decimal('2400.00'))
        self.assertEqual(AppointmentSlot.objects.filter(appointment=appointment).count(), 2)
        available_starts = [start.strftime('%H:%M') for start, _ in get_available_slots(self.service, self.booking_day)]
        self.assertNotIn('08:00', available_starts)
        self.assertIn('08:30', available_starts)

    def test_booking_requires_acknowledging_the_policy(self):
        response = self.client.post(
            reverse('appointment_request', args=[self.service.id]),
            {
                'appointment_date': self.booking_day.isoformat(),
                'appointment_time': '08:00',
                'customer_name': 'New Client',
                'customer_email': 'new@example.com',
                'mpesa_phone': '0712345678',
            },
            HTTP_HOST='localhost',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'profiles/booking.html')
        self.assertContains(response, 'booking policy')
        self.assertEqual(Appointment.objects.count(), 0)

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
        self.assertContains(response, 'Missing sandbox configuration')

    def test_callback_token_mismatch_is_shown_as_the_failure_reason(self):
        with override_settings(
            MPESA_CONSUMER_KEY='test-consumer-key',
            MPESA_CONSUMER_SECRET='test-consumer-secret',
            MPESA_SHORTCODE='174379',
            MPESA_PASSKEY='test-passkey',
            MPESA_CALLBACK_URL='https://studio.example/payments/callback/a-different-token/',
            MPESA_CALLBACK_TOKEN='test-callback-secret',
        ):
            response = self.client.post(
                reverse('start_mpesa_payment', args=[self.appointment.payment_status_token]),
                HTTP_HOST='localhost',
            )

        self.assertEqual(response.status_code, 200)
        payment = Payment.objects.get(appointment=self.appointment)
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertContains(response, 'The callback URL must include the configured callback token.')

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
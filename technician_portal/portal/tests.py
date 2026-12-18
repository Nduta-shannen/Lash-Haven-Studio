from unittest.mock import Mock, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


@override_settings(
    ALLOWED_HOSTS=['testserver'],
    MAIN_SITE_API_URL='https://lash-haven.example',
    TECHNICIAN_API_KEY='portal-test-key',
)
class TechnicianPortalTest(TestCase):

    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='technician',
            password='strong-test-password',
            is_staff=True,
        )
        self.appointment_reference = str(uuid4())

    def test_dashboard_requires_staff_login(self):
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, '/login/?next=/')

        regular_user = get_user_model().objects.create_user(
            username='customer',
            password='strong-test-password',
        )
        self.client.force_login(regular_user)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 403)

    @patch('portal.views.requests.request')
    def test_staff_dashboard_reads_schedule_from_the_configured_api(self, request_mock):
        request_mock.return_value = Mock(
            ok=True,
            json=lambda: {
                'appointments': [{
                    'reference': self.appointment_reference,
                    'service': 'Classic Lashes',
                    'customer_name': 'Test Client',
                    'customer_phone': '0712345678',
                    'status': 'confirmed',
                    'status_display': 'Confirmed',
                    'amount_paid': '500.00',
                    'balance_due': '2000.00',
                    'starts_at': '2026-12-20T09:00:00+03:00',
                    'ends_at': '2026-12-20T10:30:00+03:00',
                    'mpesa_payments': [],
                    'offline_payments': [],
                }],
            },
        )
        self.client.force_login(self.staff)

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test Client')
        self.assertContains(response, 'Classic Lashes')
        request_mock.assert_called_once()
        self.assertEqual(request_mock.call_args.kwargs['headers']['Authorization'], 'Bearer portal-test-key')
        self.assertEqual(request_mock.call_args.kwargs['headers']['X-Portal-User'], 'technician')

    @patch('portal.views.requests.request')
    def test_staff_action_posts_to_the_backend_and_returns_to_details(self, request_mock):
        request_mock.return_value = Mock(
            ok=True,
            json=lambda: {'appointment': {'reference': self.appointment_reference}},
        )
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse('appointment_action', args=[self.appointment_reference]),
            {'action': 'cancel'},
        )

        self.assertRedirects(
            response,
            reverse('appointment_detail', args=[self.appointment_reference]),
            fetch_redirect_response=False,
        )
        self.assertEqual(
            request_mock.call_args.kwargs['json'],
            {'action': 'cancel'},
        )

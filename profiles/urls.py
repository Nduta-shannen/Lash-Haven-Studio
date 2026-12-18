from django.urls import path
from . import views
from . import technician_api

urlpatterns = [
    path('', views.home, name='home'),
    path('services/', views.services, name='services'),
    path('services/<int:service_id>/availability/', views.service_availability, name='service_availability'),
    path('services/<int:service_id>/book/', views.appointment_request, name='appointment_request'),
    path('payments/<uuid:payment_status_token>/', views.payment_status, name='payment_status'),
    path('payments/<uuid:payment_status_token>/start/', views.start_mpesa_payment, name='start_mpesa_payment'),
    path('payments/callback/<str:callback_token>/', views.mpesa_callback, name='mpesa_callback'),
    path('api/technician/appointments/', technician_api.appointment_list, name='technician_appointment_list'),
    path('api/technician/appointments/<uuid:appointment_reference>/', technician_api.appointment_detail, name='technician_appointment_detail'),
    path('api/technician/appointments/<uuid:appointment_reference>/action/', technician_api.appointment_action, name='technician_appointment_action'),
    path('about/', views.about, name='about'),
    path('gallery/', views.gallery, name='gallery'),
    path('reviews/', views.reviews, name='reviews'),
    path('aftercare/', views.aftercare, name='aftercare'),
    path('faq/', views.faq, name='faq'),
    path('booking-policy/', views.booking_policy, name='booking_policy'),
    path('contact/', views.contact, name='contact'),
]
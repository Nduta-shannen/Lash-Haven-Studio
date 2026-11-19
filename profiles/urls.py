from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('services/', views.services, name='services'),
    path('services/<int:service_id>/availability/', views.service_availability, name='service_availability'),
    path('services/<int:service_id>/book/', views.appointment_request, name='appointment_request'),
    path('payments/<uuid:payment_status_token>/', views.payment_status, name='payment_status'),
    path('payments/<uuid:payment_status_token>/start/', views.start_mpesa_payment, name='start_mpesa_payment'),
    path('payments/callback/<str:callback_token>/', views.mpesa_callback, name='mpesa_callback'),
    path('about/', views.about, name='about'),

    path('contact/', views.contact, name='contact'),
]
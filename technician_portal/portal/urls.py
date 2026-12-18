from django.urls import path

from . import views


urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('appointments/<uuid:appointment_reference>/', views.appointment_detail, name='appointment_detail'),
    path('appointments/<uuid:appointment_reference>/action/', views.appointment_action, name='appointment_action'),
]

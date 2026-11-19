from django import forms


class AppointmentRequestForm(forms.Form):
    appointment_date = forms.DateField(widget=forms.HiddenInput())
    appointment_time = forms.TimeField(widget=forms.HiddenInput(), input_formats=['%H:%M'])
    customer_name = forms.CharField(max_length=120, label='Full name')
    customer_phone = forms.CharField(max_length=20, label='Phone number')
    customer_email = forms.EmailField(label='Email address')
    mpesa_phone = forms.CharField(max_length=20, label='M-Pesa number')
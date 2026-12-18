from django import forms

from .mpesa import DarajaError, normalize_phone_number


class AppointmentRequestForm(forms.Form):
    appointment_date = forms.DateField(widget=forms.HiddenInput())
    appointment_time = forms.TimeField(widget=forms.HiddenInput(), input_formats=['%H:%M'])
    customer_name = forms.CharField(max_length=120, label='Full name')
    customer_email = forms.EmailField(label='Email address')
    mpesa_phone = forms.CharField(max_length=20, label='M-Pesa number')
    policy_acknowledged = forms.BooleanField(
        required=True,
        label='I have read and agree to the booking policy.',
        widget=forms.CheckboxInput(attrs={'required': True}),
    )

    def clean_mpesa_phone(self):
        try:
            return normalize_phone_number(self.cleaned_data['mpesa_phone'])
        except DarajaError as error:
            raise forms.ValidationError(str(error)) from error
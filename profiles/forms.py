from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password

from .mpesa import DarajaError, normalize_phone_number


class AdminRecoveryForm(forms.Form):
    recovery_token = forms.CharField(
        label='Temporary recovery token',
        widget=forms.PasswordInput,
    )
    new_password = forms.CharField(
        label='New password',
        widget=forms.PasswordInput,
    )
    confirm_password = forms.CharField(
        label='Confirm new password',
        widget=forms.PasswordInput,
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('new_password')
        confirmation = cleaned_data.get('confirm_password')

        if password and confirmation and password != confirmation:
            self.add_error('confirm_password', 'The passwords do not match.')
        if password:
            try:
                validate_password(password, self.user)
            except ValidationError as error:
                self.add_error('new_password', error)
        return cleaned_data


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
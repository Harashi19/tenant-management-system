from django import forms
from django.contrib.auth.models import User
from .models import UserProfile, Room, Bed, Application, Payment, MaintenanceRequest

class UserRegistrationForm(forms.ModelForm):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    first_name = forms.CharField(max_length=30)
    last_name = forms.CharField(max_length=30)
    password = forms.CharField(widget=forms.PasswordInput)
    confirm_password = forms.CharField(widget=forms.PasswordInput)
    gender = forms.ChoiceField(choices=[('M', 'Male'), ('F', 'Female')])

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('This username is already taken.')
        return username

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', 'Passwords must match.')

    class Meta:
        model = User
        fields = ['username', 'email', 'password', 'first_name', 'last_name']

class RoomForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = ['section', 'room_number', 'capacity']

class BedForm(forms.ModelForm):
    class Meta:
        model = Bed
        fields = ['room', 'bed_number']

class ApplicationForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ['bed']

class PaymentProofForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['proof_file']

class MaintenanceRequestForm(forms.ModelForm):
    class Meta:
        model = MaintenanceRequest
        fields = ['title', 'description']

class PasswordChangeForm(forms.Form):
    current_password = forms.CharField(
        label='Current Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your current password'
        })
    )
    new_password = forms.CharField(
        label='New Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter new password'
        })
    )
    confirm_password = forms.CharField(
        label='Confirm New Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Confirm new password'
        })
    )

    def clean(self):
        cleaned_data = super().clean()
        new_password = cleaned_data.get('new_password')
        confirm_password = cleaned_data.get('confirm_password')


        if new_password != confirm_password:
            raise forms.ValidationError('New passwords do not match.')

        if len(new_password) < 8:
            raise forms.ValidationError('Password must be at least 8 characters long.')

        return cleaned_data
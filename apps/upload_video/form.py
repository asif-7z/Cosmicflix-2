from .models import video,Series_Name
from django import forms
from django.contrib.auth.forms import UserCreationForm,AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth import authenticate


class SeriesModel(forms.ModelForm):
    class Meta:
        model = Series_Name
        fields = ['Name','poster','backdrop','type','genre','detail']

class upload(forms.ModelForm):
    class Meta:
        model = video
        fields = [
            'title', 'slug', 'file', 'image', 'content', 'season_number',
            'episode_number', 'intro_start_seconds', 'intro_end_seconds',
            'recap_start_seconds', 'recap_end_seconds',
        ]

        def clean(self):
            cleaned_data = super().clean()
            user = self.cleaned_data.get('user')  # Assuming you have a user field in your model

            if not user.is_superuser:
                raise forms.ValidationError("Only superusers can create this object.")

            return cleaned_data
        

class RegisterModel(UserCreationForm):
    class Meta:
        model = User
        fields = ('username','first_name','last_name','email','password1','password2')


        widgets = {
            'username': forms.TextInput(attrs={'class': 'finput'}),
            'first_name': forms.TextInput(attrs={'class': 'finput'}),
            'last_name': forms.TextInput(attrs={'class': 'finput'}),
            'email': forms.EmailInput(attrs={'class': 'finput'}),
            'password1': forms.PasswordInput(attrs={'class': 'finput'}),
            'password2': forms.PasswordInput(attrs={'class': 'finput'}),
        }

        def clean_email(self):
            email = self.cleaned_data.get('email')
            if User.objects.filter(email=email).exists():
                raise forms.ValidationError('This email address is already in use.')
            return email


class LoginForm(forms.Form):
    username_or_email = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'finput', 'placeholder': 'Username or Email'}),
        label="Username or Email"
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'finput', 'placeholder': 'Password'}),
        label="Password"
    )

    def clean(self):
        cleaned_data = super().clean()
        username_or_email = cleaned_data.get('username_or_email')
        password = cleaned_data.get('password')

        if username_or_email and password:
            # Check if the input is an email or username
            user = authenticate(
                username=username_or_email,
                password=password
            )
            if user is None:
                from django.contrib.auth.models import User
                try:
                    # If email, find the associated username
                    username = User.objects.get(email=username_or_email).username
                    user = authenticate(username=username, password=password)
                except User.DoesNotExist:
                    pass

            if user is None:
                raise forms.ValidationError("Invalid username/email or password.")
            self.user = user
        return cleaned_data

    def get_user(self):
        return getattr(self, 'user', None)

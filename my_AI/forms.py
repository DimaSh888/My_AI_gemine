from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = (
            'username',
            'email',
            'password1',
            'password2',
        )


MODEL_CHOICES = [
    ("gemini-4-hydrogen", "Gemini 4 Hydrogen"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash"),
    ("gemini-3.6-flash", "Gemini 3.6 Flash"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite"),
    ("gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite"),
]


class ModelSelectionForm(forms.Form):
    model = forms.ChoiceField(
        choices=MODEL_CHOICES,
        label="Model",
        widget=forms.Select(attrs={
            "class": "model-select"
        })
    )

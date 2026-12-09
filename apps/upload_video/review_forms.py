from django import forms

from .models import Review


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ('rating', 'comment')
        widgets = {
            'rating': forms.RadioSelect(choices=[(value, f'{value} star') for value in range(1, 6)]),
            'comment': forms.Textarea(attrs={
                'rows': 4,
                'maxlength': 2000,
                'placeholder': 'Share what you thought about this title…',
            }),
        }

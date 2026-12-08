from django import forms
class CheckoutForm(forms.Form):
    name = forms.CharField(max_length=120)
    email = forms.EmailField()
    address = forms.CharField(max_length=200, label="Street and house number")
    postcode = forms.CharField(max_length=20)
    city = forms.CharField(max_length=100)
    country = forms.ChoiceField(choices=[("DE", "Germany")])

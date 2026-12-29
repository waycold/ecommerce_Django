from django import forms

from apps.orders.models import Profile


class CheckoutAddressForm(forms.Form):
    address_line = forms.CharField(
        max_length=255,
        required=True,
        label='Street Address',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. 123 Main St, Apt 4B',
            'autocomplete': 'street-address',
        }),
    )
    city = forms.CharField(
        max_length=100,
        required=True,
        label='City',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'City',
            'autocomplete': 'address-level2',
        }),
    )
    province = forms.CharField(
        max_length=100,
        required=True,
        label='State / Province',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'State or province',
            'autocomplete': 'address-level1',
        }),
    )
    zip_code = forms.CharField(
        max_length=20,
        required=True,
        label='Postal Code',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'ZIP / Postal code',
            'autocomplete': 'postal-code',
        }),
    )
    country = forms.CharField(
        max_length=100,
        required=True,
        initial='United States',
        label='Country',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Country',
            'autocomplete': 'country-name',
        }),
    )
    phone = forms.CharField(
        max_length=30,
        required=True,
        label='Contact Phone',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. +1 555-0199',
            'autocomplete': 'tel',
        }),
    )
    save_to_profile = forms.BooleanField(
        required=False,
        initial=True,
        label='Save this address to my profile',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


class profile_edit_form(forms.ModelForm):
    birth_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
    )

    class Meta:
        model = Profile
        fields = ['phone', 'description', 'address_line', 'city', 'province', 'zip_code', 'country', 'birth_date', 'gender']
        widgets = {
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone number'}),
            'address_line': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Street address, Apt, Suite'}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'City'}),
            'province': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'State / Province / Region'}),
            'zip_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Postal Code'}),
            'country': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Country'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Bio / Description'}),
            'gender': forms.Select(attrs={'class': 'form-control'}),
        }


class image_form(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['image']

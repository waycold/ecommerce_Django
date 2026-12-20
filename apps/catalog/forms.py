from django import forms
from apps.catalog.models import Comments, Item, Category, Brand, Supplier


class comments_form(forms.ModelForm):
    body = forms.CharField(
        label='',
        required=True,
        error_messages={'required': 'Please enter your review.'},
        widget=forms.Textarea(attrs={'placeholder': 'Write your review here...', 'rows': 3, 'class': 'form-control', 'id': 'id_comment_body'})
    )
    rating = forms.IntegerField(
        min_value=1,
        max_value=5,
        required=True,
        error_messages={
            'required': 'Please select a star rating from 1 to 5.',
            'min_value': 'Rating must be at least 1 star.',
            'max_value': 'Rating cannot exceed 5 stars.',
        },
        widget=forms.HiddenInput(attrs={'id': 'id_rating_hidden'})
    )

    class Meta:
        model = Comments
        fields = ['body', 'rating']


class product_form(forms.ModelForm):
    category = forms.ModelChoiceField(queryset=Category.objects.all(), required=False, widget=forms.Select(attrs={'class': 'form-control'}))
    brand = forms.ModelChoiceField(queryset=Brand.objects.all(), required=False, widget=forms.Select(attrs={'class': 'form-control'}))
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.all(), required=False, widget=forms.Select(attrs={'class': 'form-control'}))

    class Meta:
        model = Item
        fields = ['title', 'description', 'price', 'cost', 'stock', 'minimum_stock', 'category', 'brand', 'supplier', 'label', 'img', 'is_active']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Product Title'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Description'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'Price'}),
            'cost': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'Cost'}),
            'stock': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Current Stock'}),
            'minimum_stock': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Minimum Stock'}),
            'label': forms.Select(attrs={'class': 'form-control'}),
            'img': forms.FileInput(attrs={'class': 'form-control-file'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class edit_product_form(product_form):
    pass

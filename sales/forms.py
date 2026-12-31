from django import forms
from django.forms import inlineformset_factory
from django.db.models import Q
from .models import Sale, SaleItem
from .services import SalesOperationError, SalesService
from inventory.services import InventoryService
from products.models import Product


class SaleForm(forms.ModelForm):
    class Meta:
        model = Sale
        fields = ['sale_date', 'customer_name', 'payment_method', 'notes']
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sale_date'].label = 'Fecha de venta'
        self.fields['customer_name'].label = 'Cliente (opcional)'
        self.fields['payment_method'].label = 'Forma de pago'
        self.fields['notes'].label = 'Notas (opcional)'


class SaleCreateForm(SaleForm):
    operation_key = forms.UUIDField(widget=forms.HiddenInput)


class SaleItemForm(forms.ModelForm):
    class Meta:
        model = SaleItem
        fields = ['product', 'quantity', 'unit_price']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        eligible = Q(active=True, is_sellable=True, is_stock_tracked=True)
        selected = Q()
        if self.instance and self.instance.product_id:
            selected |= Q(pk=self.instance.product_id)
        if self.is_bound:
            posted_product = self.data.get(self.add_prefix('product'))
            if posted_product:
                selected |= Q(pk=posted_product)
        self.fields['product'].queryset = Product.objects.filter(eligible | selected).distinct().order_by('name')
        self.fields['product'].label = 'Producto y existencia disponible'
        self.fields['product'].label_from_instance = self._product_label
        self.fields['quantity'].label = 'Cantidad de presentaciones'
        self.fields['quantity'].help_text = 'Ejemplo: 1 arroba de 12,5 kg o 2 bolsas de 500 g.'
        self.fields['unit_price'].label = 'Precio por presentación (COP)'
        self.fields['unit_price'].help_text = 'Escribe el precio que cobras por cada presentación.'

    @staticmethod
    def _product_label(product):
        if not product.is_stock_tracked:
            return f'{product.name} · inventario no controlado'
        stock = InventoryService.get_stock(product)
        unit = product.sale_unit_quantity or 0
        if product.base_unit == Product.BaseUnit.G and unit:
            kilos = stock / 1000
            kilos_text = f'{kilos:,.3f}'.rstrip('0').rstrip('.').replace(',', '@').replace('.', ',').replace('@', '.')
            presentations = stock / unit
            presentation_text = f'{presentations:,.2f}'.rstrip('0').rstrip('.').replace(',', '@').replace('.', ',').replace('@', '.')
            availability = f'{kilos_text} kg disponibles ({presentation_text} presentaciones)'
        else:
            availability = f'{stock} disponibles'
        if not product.active:
            availability += ' · archivado'
        if not product.is_sellable:
            availability += ' · no habilitado para venta'
        return f'{product.name} · {availability}'

    def clean(self):
        cleaned_data = super().clean()
        product = cleaned_data.get('product')
        if product is None or cleaned_data.get('DELETE'):
            return cleaned_data

        current_product_id = self.instance.product_id if self.instance.pk else None
        if current_product_id == product.pk:
            return cleaned_data

        try:
            SalesService.validate_product_eligibility(product)
        except SalesOperationError as exc:
            self.add_error('product', str(exc))
        return cleaned_data


SaleItemFormSet = inlineformset_factory(
    Sale,
    SaleItem,
    form=SaleItemForm,
    extra=1,
    can_delete=True,
)

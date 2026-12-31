from django import forms
from django.forms import inlineformset_factory
from django.db.models import Q
from decimal import Decimal, InvalidOperation
from .models import Sale, SaleItem
from .services import SalesOperationError, SalesService
from inventory.services import InventoryService
from products.models import Product


class CommaDecimalField(forms.DecimalField):
    """Accept Colombian comma decimals as well as HTML dot notation."""

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip().replace(',', '.')
        try:
            return super().to_python(value)
        except (InvalidOperation, ValueError):
            raise forms.ValidationError('Escribe un número válido, por ejemplo 13,2 o 13.2.')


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
    sale_weight_kg = CommaDecimalField(
        label='Peso exacto (kg)', required=False, max_digits=15, decimal_places=3,
        min_value=Decimal('0.001'),
        help_text='Para venta a granel. Ejemplo: 13,2 o 13.2 kg.',
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )
    total_amount = forms.IntegerField(
        label='Valor total de la venta (COP)', required=False, min_value=1,
        help_text='Para venta a granel. Es el valor autorizado en el comprobante.',
        widget=forms.NumberInput(attrs={'min': '1', 'step': '1'}),
    )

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
        self.fields['quantity'].required = False
        self.fields['quantity'].label = 'Cantidad de presentaciones'
        self.fields['quantity'].help_text = 'Ejemplo: 1 arroba de 12,5 kg o 2 bolsas de 500 g.'
        self.fields['unit_price'].required = False
        self.fields['unit_price'].label = 'Precio por presentación (COP)'
        self.fields['unit_price'].help_text = 'Escribe el precio que cobras por cada presentación.'
        if self.instance and self.instance.pk and self.instance.product_id:
            if self.instance.product.sale_mode == Product.SaleMode.BULK:
                self.initial['sale_weight_kg'] = (
                    self.instance.unit_quantity_base_snapshot / Decimal('1000')
                    if self.instance.unit_quantity_base_snapshot is not None else None
                )
                self.initial['total_amount'] = self.instance.unit_price
        self.order_fields(['product', 'quantity', 'unit_price', 'sale_weight_kg', 'total_amount'])

    @staticmethod
    def _product_label(product):
        if not product.is_stock_tracked:
            return f'{product.name} · inventario no controlado'
        stock = InventoryService.get_stock(product)
        if product.sale_mode == Product.SaleMode.BULK:
            kilos_text = f'{stock / 1000:,.3f}'.rstrip('0').rstrip('.').replace(',', '@').replace('.', ',').replace('@', '.')
            return f'{product.name} · A granel · {kilos_text} kg disponibles'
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

        if product.sale_mode == Product.SaleMode.BULK:
            weight_kg = cleaned_data.get('sale_weight_kg')
            total_amount = cleaned_data.get('total_amount')
            if weight_kg is None:
                self.add_error('sale_weight_kg', 'Indica el peso exacto de esta venta en kg.')
            if total_amount is None:
                self.add_error('total_amount', 'Indica el valor total autorizado en el comprobante.')
            if weight_kg is not None and total_amount is not None:
                cleaned_data['quantity'] = 1
                cleaned_data['unit_price'] = total_amount
                cleaned_data['sale_weight_grams'] = (weight_kg * Decimal('1000')).quantize(Decimal('0.001'))
                # SaleItem.full_clean() runs after this method and validates the
                # model snapshot. Keep the calculated weight on the instance so
                # that model validation sees the same value as the form.
                self.instance.unit_quantity_base_snapshot = cleaned_data['sale_weight_grams']
        else:
            if cleaned_data.get('quantity') is None:
                self.add_error('quantity', 'Indica cuántas presentaciones vendes.')
            if cleaned_data.get('unit_price') is None:
                self.add_error('unit_price', 'Indica el precio de cada presentación.')
            cleaned_data['sale_weight_grams'] = None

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

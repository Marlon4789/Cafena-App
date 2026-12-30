from decimal import Decimal

from django import forms

from expenses.models import Expense
from inventory.models import InventoryMovement
from products.models import Product


class InventoryFilterForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        required=False,
        label='Producto',
        empty_label='Todos los productos',
    )
    movement_type = forms.ChoiceField(
        required=False,
        label='Tipo de movimiento',
        choices=[('', 'Todos los movimientos'), *InventoryMovement.MovementType.choices],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = Product.objects.filter(
            is_stock_tracked=True,
        ).order_by('name')


class PurchaseReceiptForm(forms.Form):
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    expense = forms.ModelChoiceField(
        queryset=Expense.objects.none(),
        label='Gasto existente',
        empty_label='Selecciona el gasto que financia la compra',
        help_text='El gasto no se modifica; solo se asigna parte de su valor a esta entrada.',
    )
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label='Producto',
        empty_label='Selecciona un producto inventariable',
    )
    quantity = forms.DecimalField(
        label='Cantidad comprada',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )
    cost = forms.DecimalField(
        label='Costo asignado (COP)',
        required=False,
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0.01'),
        help_text='Opcional. Si lo omites, se asigna el saldo pendiente del gasto.',
        widget=forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'}),
    )
    notes = forms.CharField(
        label='Observaciones',
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['expense'].queryset = Expense.objects.select_related('category').order_by('-date', '-pk')
        self.fields['product'].queryset = Product.objects.filter(
            is_stock_tracked=True,
            active=True,
        ).order_by('name')


class InventoryAdjustmentForm(forms.Form):
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label='Producto',
        empty_label='Selecciona un producto inventariable',
    )
    movement_type = forms.ChoiceField(
        label='Tipo de ajuste',
        choices=(
            (InventoryMovement.MovementType.ADJUSTMENT_IN, 'Ajuste positivo · sobrante físico'),
            (InventoryMovement.MovementType.ADJUSTMENT_OUT, 'Ajuste negativo · faltante o merma'),
        ),
    )
    quantity = forms.DecimalField(
        label='Cantidad',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )
    unit_cost = forms.DecimalField(
        label='Costo unitario (COP)',
        required=False,
        max_digits=14,
        decimal_places=8,
        min_value=Decimal('0'),
        help_text='Solo aplica a ajustes positivos. Los negativos heredan el costo FIFO.',
        widget=forms.NumberInput(attrs={'min': '0', 'step': '0.00000001'}),
    )
    reason = forms.CharField(
        label='Motivo',
        help_text='Los ajustes requieren un motivo verificable.',
        widget=forms.Textarea(attrs={'rows': 2}),
    )
    notes = forms.CharField(
        label='Observaciones',
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = Product.objects.filter(
            is_stock_tracked=True,
            active=True,
        ).order_by('name')

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get('movement_type') == InventoryMovement.MovementType.ADJUSTMENT_OUT
            and cleaned_data.get('unit_cost') is not None
        ):
            self.add_error('unit_cost', 'Los ajustes negativos heredan el costo de sus capas FIFO.')
        return cleaned_data

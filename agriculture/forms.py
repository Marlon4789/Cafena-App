from decimal import Decimal

from django import forms

from agriculture.models import AgriculturalActivity, CropCycle, Farm, Lot
from products.models import Product


class LotForm(forms.ModelForm):
    class Meta:
        model = Lot
        fields = ['farm', 'code', 'name', 'area_ha', 'current_tree_count', 'status', 'notes']
        help_texts = {
            'code': 'Identificador corto dentro de la finca, por ejemplo L-01.',
            'area_ha': 'Área del lote en hectáreas.',
            'current_tree_count': 'Opcional. Número aproximado de árboles hoy.',
        }
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['farm'].queryset = Farm.objects.filter(owner=user).order_by('name')
        # Moving a lot would rewrite the farm of its cycles and harvests in the traceability.
        if self.instance.pk:
            self.fields['farm'].disabled = True


class FarmForm(forms.ModelForm):
    class Meta:
        model = Farm
        fields = ['name', 'code', 'department', 'municipality', 'address', 'total_area_ha', 'notes', 'active']
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
        }


class CropCycleForm(forms.ModelForm):
    class Meta:
        model = CropCycle
        fields = ['lot', 'cycle_type', 'start_date', 'end_date', 'planted_tree_count', 'notes']
        help_texts = {
            'end_date': 'Déjala vacía mientras el ciclo siga abierto.',
            'planted_tree_count': 'Opcional. Árboles sembrados al iniciar el ciclo.',
        }
        widgets = {
            'start_date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'end_date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['lot'].queryset = Lot.objects.filter(farm__owner=user).select_related('farm').order_by(
            'farm__name', 'code',
        )
        # Moving a cycle would rewrite the lot and farm of its activities and harvests.
        if self.instance.pk:
            self.fields['lot'].disabled = True


class AgriculturalActivityForm(forms.ModelForm):
    class Meta:
        model = AgriculturalActivity
        fields = ['crop_cycle', 'activity_type', 'performed_on', 'notes']
        widgets = {
            'performed_on': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['crop_cycle'].queryset = CropCycle.objects.filter(
            lot__farm__owner=user,
        ).select_related('lot', 'lot__farm')
        # Moving an activity would shift its inputs and labor to another cycle.
        if self.instance.pk:
            self.fields['crop_cycle'].disabled = True


class HarvestCreateForm(forms.Form):
    crop_cycle = forms.ModelChoiceField(
        queryset=CropCycle.objects.none(),
        label='Ciclo de cultivo',
    )
    harvested_on = forms.DateField(
        label='Fecha de cosecha',
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )
    notes = forms.CharField(
        label='Notas',
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['crop_cycle'].queryset = CropCycle.objects.filter(
            lot__farm__owner=user,
        ).select_related('lot', 'lot__farm').order_by('-start_date')


class HarvestInventoryForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.filter(
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.CHERRY,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
        ).order_by('name'),
        label='Producto de café cereza',
        empty_label='Selecciona café cereza',
        help_text='Debe ser café cereza inventariable con unidad base en gramos.',
    )
    quantity_kg = forms.DecimalField(
        label='Cantidad recolectada (kg)',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        help_text='Se convertirá explícitamente a gramos para el inventario.',
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )

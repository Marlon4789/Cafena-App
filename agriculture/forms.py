from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from agriculture.models import (
    AgriculturalActivity,
    CropCycle,
    Farm,
    Lot,
    ProductionBatch,
    QualityAssessment,
)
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


class ActivityInputForm(forms.Form):
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label='Insumo agrícola',
        empty_label='Selecciona un insumo',
        help_text='Solo aparecen insumos activos con control de inventario.',
    )
    quantity = forms.DecimalField(
        label='Cantidad',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        help_text='Se descuenta en la unidad base del producto.',
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )
    notes = forms.CharField(
        label='Observaciones',
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = Product.objects.filter(
            item_type=Product.ItemType.AGRICULTURAL_INPUT,
            is_stock_tracked=True,
            active=True,
        ).order_by('name')


class ActivityLaborForm(forms.Form):
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    worker_name = forms.CharField(
        label='Nombre del trabajador',
        max_length=160,
        help_text='Escribe el nombre de la persona que realizó la labor.',
    )
    hours = forms.DecimalField(
        label='Horas',
        max_digits=8,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'}),
    )
    hourly_rate = forms.DecimalField(
        label='Tarifa por hora (COP)',
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        widget=forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
    )
    notes = forms.CharField(
        label='Observaciones',
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )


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


class ProductionBatchForm(forms.ModelForm):
    output_product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label='Producto de salida',
        empty_label='Selecciona café de salida',
    )
    output_quantity = forms.DecimalField(
        label='Cantidad de salida (g)',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )

    class Meta:
        model = ProductionBatch
        fields = ['code', 'process_type', 'started_at', 'finished_at', 'notes']
        help_texts = {
            'code': 'Identificador único del lote. También evita publicar dos veces la misma transformación.',
            'finished_at': 'Opcional mientras el proceso siga abierto.',
        }
        widgets = {
            'started_at': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'},
            ),
            'finished_at': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'},
            ),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['started_at'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S%z']
        self.fields['finished_at'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S%z']
        self.fields['output_product'].queryset = Product.objects.filter(
            item_type=Product.ItemType.COFFEE,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
            active=True,
        ).order_by('name')


class ProductionInputLineForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label='Producto de entrada',
        empty_label='Selecciona café de entrada',
    )
    quantity = forms.DecimalField(
        label='Cantidad (g)',
        max_digits=15,
        decimal_places=3,
        min_value=Decimal('0.001'),
        widget=forms.NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = Product.objects.filter(
            item_type=Product.ItemType.COFFEE,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
            active=True,
        ).order_by('name')


class BaseProductionInputFormSet(forms.BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not any(form.cleaned_data.get('product') for form in self.forms):
            raise ValidationError('Indica al menos un producto de entrada.')


ProductionInputFormSet = forms.formset_factory(
    ProductionInputLineForm,
    formset=BaseProductionInputFormSet,
    extra=1,
    max_num=20,
    validate_max=True,
)


class QualityAssessmentForm(forms.ModelForm):
    class Meta:
        model = QualityAssessment
        fields = ['assessed_on', 'factor', 'moisture_pct', 'defects_pct', 'broca_pct', 'score', 'notes']
        help_texts = {
            'factor': 'Se registra como fue reportado; Cafena aún no define su unidad o escala.',
            'score': 'Se registra como fue reportada; no se calcula automáticamente.',
        }
        widgets = {
            'assessed_on': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

from django import forms

from .models import Product


class ProductForm(forms.ModelForm):
    item_type = forms.ChoiceField(choices=Product.ItemType.choices, required=True)

    class Meta:
        model = Product
        fields = [
            'name', 'description', 'item_type', 'coffee_stage', 'base_unit',
            'sale_mode', 'sale_unit_quantity', 'is_sellable', 'is_stock_tracked', 'sale_price',
            'production_cost', 'active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        labels = {
            'name': 'Nombre del producto',
            'description': 'Descripción (opcional)',
            'item_type': 'Tipo de producto',
            'coffee_stage': 'Etapa del café',
            'base_unit': 'Unidad base',
            'sale_mode': 'Modalidad de venta',
            'sale_unit_quantity': 'Contenido por presentación',
            'is_sellable': '¿Se puede vender?',
            'is_stock_tracked': '¿Controlar inventario?',
            'sale_price': 'Precio por presentación (COP)',
            'production_cost': 'Costo histórico (COP, opcional)',
            'active': 'Disponible para nuevas operaciones',
        }
        for name, label in labels.items():
            self.fields[name].label = label
        self.fields['sale_mode'].required = False
        self.fields['sale_mode'].initial = Product.SaleMode.PRESENTATION
        self.fields['sale_unit_quantity'].help_text = 'Ejemplo: 500 g por bolsa o 12.500 g por arroba de pergamino.'
        self.fields['sale_mode'].help_text = (
            'A granel permite registrar el peso exacto y el valor total del comprobante; '
            'por presentación usa unidades enteras y precio por unidad.'
        )
        self.fields['is_stock_tracked'].help_text = 'Actívalo para que las compras y ventas actualicen existencias.'
        self.fields['active'].help_text = 'Desmárcalo para archivar sin borrar compras, ventas ni movimientos.'

    def clean_sale_mode(self):
        return self.cleaned_data.get('sale_mode') or Product.SaleMode.PRESENTATION

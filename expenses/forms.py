from django import forms
from .models import Expense


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['date', 'category', 'description', 'amount']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date'].label = 'Fecha del gasto'
        self.fields['category'].label = 'Categoría'
        self.fields['category'].help_text = 'Usa una categoría de finca o general según cómo organices tu operación.'
        self.fields['description'].label = 'Descripción'
        self.fields['description'].help_text = 'Ejemplo: jornales de recolección, transporte o internet.'
        self.fields['amount'].label = 'Valor total (COP)'

import uuid

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect, render

from inventory.forms import InventoryAdjustmentForm, InventoryFilterForm, PurchaseReceiptForm
from inventory.models import InventoryEntry, InventoryMovement
from inventory.purchases import PurchaseReceiptError, receive_purchase
from inventory.services import InventoryOperationError, InventoryService
from products.models import Product


def _stock_rows():
    rows = []
    for product in Product.objects.filter(is_stock_tracked=True).order_by('name'):
        rows.append({
            'product': product,
            'quantity': InventoryService.get_stock(product),
        })
    return rows


@staff_member_required
def inventory_list(request):
    filter_form = InventoryFilterForm(request.GET or None)
    movements = InventoryMovement.objects.select_related(
        'product', 'expense', 'expense__category', 'source_movement', 'created_by',
    ).order_by('-occurred_at', '-pk')
    if filter_form.is_valid():
        if filter_form.cleaned_data.get('product'):
            movements = movements.filter(product=filter_form.cleaned_data['product'])
        if filter_form.cleaned_data.get('movement_type'):
            movements = movements.filter(movement_type=filter_form.cleaned_data['movement_type'])

    return render(request, 'inventory/list.html', {
        'historical_entries': InventoryEntry.objects.order_by('-date', '-created_at'),
        'stock_rows': _stock_rows(),
        'movements': movements,
        'filter_form': filter_form,
    })


def _render_purchase_form(request, form):
    return render(request, 'inventory/purchase_form.html', {
        'form': form,
        'has_expenses': form.fields['expense'].queryset.exists(),
        'has_products': form.fields['product'].queryset.exists(),
    })


@staff_member_required
def purchase_create(request):
    if request.method == 'POST':
        form = PurchaseReceiptForm(request.POST)
        if form.is_valid():
            operation_key = str(form.cleaned_data['operation_key'])
            already_exists = InventoryMovement.objects.filter(operation_key=operation_key).exists()
            try:
                receive_purchase(
                    form.cleaned_data['expense'],
                    form.cleaned_data['product'],
                    form.cleaned_data['quantity'],
                    cost=form.cleaned_data['cost'],
                    operation_key=operation_key,
                    created_by=request.user,
                    notes=form.cleaned_data['notes'],
                )
            except PurchaseReceiptError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request,
                    'Esta entrada ya estaba registrada.' if already_exists
                    else 'Compra ingresada al inventario operativo.',
                )
                return redirect('inventory_list')
    else:
        form = PurchaseReceiptForm(initial={'operation_key': uuid.uuid4()})
    return _render_purchase_form(request, form)


def _render_adjustment_form(request, form):
    return render(request, 'inventory/adjustment_form.html', {
        'form': form,
        'has_products': form.fields['product'].queryset.exists(),
    })


@staff_member_required
def adjustment_create(request):
    if request.method == 'POST':
        form = InventoryAdjustmentForm(request.POST)
        if form.is_valid():
            try:
                _result, created = InventoryService.record_adjustment(
                    form.cleaned_data['product'],
                    form.cleaned_data['quantity'],
                    movement_type=form.cleaned_data['movement_type'],
                    reason=form.cleaned_data['reason'],
                    unit_cost=form.cleaned_data['unit_cost'],
                    notes=form.cleaned_data['notes'],
                    created_by=request.user,
                    operation_key=str(form.cleaned_data['operation_key']),
                    return_created=True,
                )
            except InventoryOperationError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request,
                    'Ajuste registrado en el inventario operativo.' if created
                    else 'Este ajuste ya estaba registrado; no se duplicó el movimiento.',
                )
                return redirect('inventory_list')
    else:
        form = InventoryAdjustmentForm(initial={'operation_key': uuid.uuid4()})
    return _render_adjustment_form(request, form)

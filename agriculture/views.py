import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from agriculture.forms import (
    ActivityInputForm, ActivityLaborForm, AgriculturalActivityForm, CropCycleForm, FarmForm,
    HarvestCreateForm, HarvestInventoryForm, LotForm,
    ProductionBatchForm, ProductionInputFormSet, QualityAssessmentForm,
)
from agriculture.costing import activity_cost, activity_input_cost
from agriculture.models import (
    ActivityInput,
    AgriculturalActivity,
    CropCycle,
    Farm,
    Harvest,
    Lot,
    ProductionBatch,
    QualityAssessment,
)
from agriculture.services import (
    ActivityInputError,
    ActivityLaborError,
    HarvestAlreadyRegisteredError,
    HarvestRegistrationError,
    record_activity_input,
    record_activity_labor,
    BatchTransformationError,
    register_batch_transformation,
    register_harvest_inventory,
)
from agriculture.traceability import trace_sale_item
from inventory.models import InventoryMovement
from products.models import Product
from sales.models import SaleItem
from kaboha_finance.decorators import staff_required


@login_required
def farm_list(request):
    farms = Farm.objects.filter(owner=request.user).order_by('name')
    return render(request, 'agriculture/farm_list.html', {'farms': farms})


@login_required
def farm_create(request):
    if request.method == 'POST':
        form = FarmForm(request.POST)
        if form.is_valid():
            farm = form.save(commit=False)
            farm.owner = request.user
            farm.save()
            messages.success(request, 'Finca creada.')
            return redirect('farm_list')
    else:
        form = FarmForm()
    return render(request, 'agriculture/farm_form.html', {'form': form, 'title': 'Nueva finca'})


@login_required
def farm_edit(request, pk):
    farm = get_object_or_404(Farm, pk=pk, owner=request.user)
    if request.method == 'POST':
        form = FarmForm(request.POST, instance=farm)
        if form.is_valid():
            form.save()
            messages.success(request, 'Finca actualizada.')
            return redirect('farm_list')
    else:
        form = FarmForm(instance=farm)
    return render(request, 'agriculture/farm_form.html', {'form': form, 'title': 'Editar finca'})


@login_required
def lot_list(request):
    lots = Lot.objects.filter(farm__owner=request.user).select_related('farm').order_by('farm__name', 'code')
    return render(request, 'agriculture/lot_list.html', {'lots': lots})


@login_required
def lot_create(request):
    if request.method == 'POST':
        form = LotForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Lote creado.')
            return redirect('lot_list')
    else:
        form = LotForm(user=request.user)
    return render(request, 'agriculture/lot_form.html', {
        'form': form,
        'title': 'Nuevo lote',
        'has_farms': form.fields['farm'].queryset.exists(),
    })


@login_required
def lot_edit(request, pk):
    lot = get_object_or_404(Lot, pk=pk, farm__owner=request.user)
    if request.method == 'POST':
        form = LotForm(request.POST, instance=lot, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Lote actualizado.')
            return redirect('lot_list')
    else:
        form = LotForm(instance=lot, user=request.user)
    return render(request, 'agriculture/lot_form.html', {'form': form, 'title': 'Editar lote', 'has_farms': True})


@login_required
def crop_cycle_list(request):
    cycles = CropCycle.objects.filter(lot__farm__owner=request.user).select_related('lot', 'lot__farm')
    return render(request, 'agriculture/crop_cycle_list.html', {'cycles': cycles})


@login_required
def crop_cycle_create(request):
    if request.method == 'POST':
        form = CropCycleForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Ciclo de cultivo creado.')
            return redirect('crop_cycle_list')
    else:
        form = CropCycleForm(user=request.user)
    return render(request, 'agriculture/crop_cycle_form.html', {
        'form': form,
        'title': 'Nuevo ciclo de cultivo',
        'has_lots': form.fields['lot'].queryset.exists(),
    })


@login_required
def crop_cycle_edit(request, pk):
    cycle = get_object_or_404(CropCycle, pk=pk, lot__farm__owner=request.user)
    if request.method == 'POST':
        form = CropCycleForm(request.POST, instance=cycle, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Ciclo de cultivo actualizado.')
            return redirect('crop_cycle_list')
    else:
        form = CropCycleForm(instance=cycle, user=request.user)
    return render(request, 'agriculture/crop_cycle_form.html', {
        'form': form, 'title': 'Editar ciclo de cultivo', 'has_lots': True,
    })


@login_required
def activity_list(request):
    activities = AgriculturalActivity.objects.filter(
        crop_cycle__lot__farm__owner=request.user,
    ).select_related('crop_cycle', 'crop_cycle__lot', 'crop_cycle__lot__farm')
    return render(request, 'agriculture/activity_list.html', {'activities': activities})


def _activity_detail_context(activity, *, input_form=None, labor_form=None, can_record_input=True):
    input_form = input_form or ActivityInputForm(initial={'operation_key': uuid.uuid4()})
    labor_form = labor_form or ActivityLaborForm(initial={'operation_key': uuid.uuid4()})
    inputs = list(activity.inputs.all())
    for activity_input in inputs:
        activity_input.calculated_cost = activity_input_cost(activity_input)
    return {
        'activity': activity,
        'inputs': inputs,
        'labor_records': activity.labor_records.select_related('performed_by'),
        'cost_summary': activity_cost(activity),
        'input_form': input_form,
        'labor_form': labor_form,
        'has_input_products': input_form.fields['product'].queryset.exists(),
        'can_record_input': can_record_input,
    }


def _get_activity_for_user(pk, user):
    return get_object_or_404(
        AgriculturalActivity.objects.select_related(
            'crop_cycle', 'crop_cycle__lot', 'crop_cycle__lot__farm',
        ).prefetch_related(
            Prefetch(
                'inputs',
                queryset=ActivityInput.objects.select_related('product').prefetch_related('inventory_movements'),
            ),
        ),
        pk=pk,
        crop_cycle__lot__farm__owner=user,
    )


@login_required
def activity_detail(request, pk):
    activity = _get_activity_for_user(pk, request.user)
    return render(
        request,
        'agriculture/activity_detail.html',
        _activity_detail_context(activity, can_record_input=request.user.is_staff),
    )


@staff_required
@require_POST
def activity_input_create(request, pk):
    activity = _get_activity_for_user(pk, request.user)
    form = ActivityInputForm(request.POST)
    if form.is_valid():
        try:
            activity_input, movements = record_activity_input(
                activity,
                form.cleaned_data['product'],
                form.cleaned_data['quantity'],
                notes=form.cleaned_data['notes'],
                created_by=request.user,
                operation_key=form.cleaned_data['operation_key'],
            )
        except ActivityInputError as exc:
            form.add_error(None, str(exc))
        else:
            if movements:
                messages.success(
                    request,
                    f'Insumo registrado: {activity_input.quantity} de {activity_input.product.name} '
                    'se descontaron del inventario.',
                )
            else:
                messages.info(request, 'Este insumo ya había sido registrado; no se volvió a descontar inventario.')
            return redirect('activity_detail', pk=activity.pk)
    return render(
        request,
        'agriculture/activity_detail.html',
        _activity_detail_context(
            activity,
            input_form=form,
            labor_form=ActivityLaborForm(initial={'operation_key': uuid.uuid4()}),
            can_record_input=True,
        ),
    )


@login_required
@require_POST
def activity_labor_create(request, pk):
    activity = _get_activity_for_user(pk, request.user)
    form = ActivityLaborForm(request.POST)
    if form.is_valid():
        try:
            _labor, created = record_activity_labor(
                activity,
                worker_name=form.cleaned_data['worker_name'],
                hours=form.cleaned_data['hours'],
                hourly_rate=form.cleaned_data['hourly_rate'],
                notes=form.cleaned_data['notes'],
                operation_key=form.cleaned_data['operation_key'],
            )
        except ActivityLaborError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                'Mano de obra registrada.' if created else 'Esta mano de obra ya había sido registrada.',
            )
            return redirect('activity_detail', pk=activity.pk)
    return render(
        request,
        'agriculture/activity_detail.html',
        _activity_detail_context(
            activity,
            input_form=ActivityInputForm(initial={'operation_key': uuid.uuid4()}),
            labor_form=form,
        ),
    )


@login_required
def activity_create(request):
    if request.method == 'POST':
        form = AgriculturalActivityForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Actividad registrada.')
            return redirect('activity_list')
    else:
        form = AgriculturalActivityForm(user=request.user)
    return render(request, 'agriculture/activity_form.html', {
        'form': form,
        'title': 'Nueva actividad',
        'has_cycles': form.fields['crop_cycle'].queryset.exists(),
    })


@login_required
def activity_edit(request, pk):
    activity = get_object_or_404(AgriculturalActivity, pk=pk, crop_cycle__lot__farm__owner=request.user)
    if request.method == 'POST':
        form = AgriculturalActivityForm(request.POST, instance=activity, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Actividad actualizada.')
            return redirect('activity_list')
    else:
        form = AgriculturalActivityForm(instance=activity, user=request.user)
    return render(request, 'agriculture/activity_form.html', {
        'form': form, 'title': 'Editar actividad', 'has_cycles': True,
    })


@login_required
def harvest_list(request):
    harvests = Harvest.objects.filter(crop_cycle__lot__farm__owner=request.user).select_related(
        'crop_cycle', 'crop_cycle__lot', 'crop_cycle__lot__farm', 'inventory_movement',
    ).annotate(inventory_movement_id=F('inventory_movement__pk')).order_by(
        '-harvested_on', '-created_at',
    )
    return render(request, 'agriculture/harvest_list.html', {'harvests': harvests})


@login_required
def harvest_create(request):
    if request.method == 'POST':
        form = HarvestCreateForm(request.POST, user=request.user)
        if form.is_valid():
            harvest = Harvest.objects.create(
                crop_cycle=form.cleaned_data['crop_cycle'],
                harvested_on=form.cleaned_data['harvested_on'],
                notes=form.cleaned_data['notes'],
            )
            messages.info(request, 'Cosecha creada como pendiente; registra su cantidad para confirmarla en inventario.')
            return redirect('harvest_inventory_register', pk=harvest.pk)
    else:
        form = HarvestCreateForm(initial={'harvested_on': timezone.localdate()}, user=request.user)
    return render(request, 'agriculture/harvest_form.html', {'form': form})


@login_required
def harvest_register_inventory(request, pk):
    harvest = get_object_or_404(
        Harvest.objects.select_related('crop_cycle', 'crop_cycle__lot', 'crop_cycle__lot__farm'),
        pk=pk,
        crop_cycle__lot__farm__owner=request.user,
    )
    if hasattr(harvest, 'inventory_movement'):
        messages.warning(request, 'Esta cosecha ya fue registrada en inventario.')
        return redirect('harvest_list')

    if request.method == 'POST':
        form = HarvestInventoryForm(request.POST)
        if form.is_valid():
            try:
                movement = register_harvest_inventory(
                    harvest,
                    form.cleaned_data['product'],
                    form.cleaned_data['quantity_kg'],
                    created_by=request.user,
                )
            except HarvestAlreadyRegisteredError as exc:
                messages.warning(request, str(exc))
                return redirect('harvest_list')
            except HarvestRegistrationError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request,
                    f'Cosecha registrada: {movement.quantity} g de {movement.product.name} ingresaron al inventario.',
                )
                return redirect('harvest_list')
    else:
        form = HarvestInventoryForm()

    return render(request, 'agriculture/harvest_register.html', {
        'harvest': harvest,
        'form': form,
        'has_cherry_products': form.fields['product'].queryset.exists(),
    })


def _production_batch_context(batch):
    movement_rows = list(batch.inventory_movements.select_related('product', 'source_movement').order_by('pk'))
    input_rows = [
        row for row in movement_rows
        if row.movement_type == InventoryMovement.MovementType.TRANSFORMATION_OUT
    ]
    output_rows = [
        row for row in movement_rows
        if row.movement_type == InventoryMovement.MovementType.TRANSFORMATION_IN
    ]
    input_cost = sum(
        (row.quantity * row.unit_cost for row in input_rows if row.unit_cost is not None),
        0,
    )
    cost_complete = bool(input_rows) and all(row.unit_cost is not None for row in input_rows)
    sales = list(
        SaleItem.objects.filter(
            inventory_movements__source_movement__production_batch=batch,
        ).select_related('sale', 'product').distinct().order_by('-sale__sale_date', '-pk')
    )
    for sale_item in sales:
        sale_item.origin_shares = trace_sale_item(sale_item)
    return {
        'batch': batch,
        'input_rows': input_rows,
        'output_rows': output_rows,
        'input_cost': input_cost,
        'cost_complete': cost_complete,
        'quality_assessments': batch.quality_assessments.all(),
        'sales': sales,
    }


@staff_required
def production_batch_list(request):
    batches = ProductionBatch.objects.select_related('created_by').prefetch_related(
        Prefetch(
            'inventory_movements',
            queryset=InventoryMovement.objects.filter(
                movement_type__in=(
                    InventoryMovement.MovementType.TRANSFORMATION_IN,
                    InventoryMovement.MovementType.TRANSFORMATION_OUT,
                ),
            ).select_related('product').order_by('pk'),
            to_attr='production_movement_rows',
        ),
    )
    for batch in batches:
        batch.input_rows = [
            row for row in batch.production_movement_rows
            if row.movement_type == InventoryMovement.MovementType.TRANSFORMATION_OUT
        ]
        batch.output_row = next(
            (
                row for row in batch.production_movement_rows
                if row.movement_type == InventoryMovement.MovementType.TRANSFORMATION_IN
            ),
            None,
        )
    return render(request, 'agriculture/production_batch_list.html', {'batches': batches})


@staff_required
def production_batch_create(request):
    existing = None
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        if code:
            existing = ProductionBatch.objects.filter(code=code).first()
        if existing and existing.inventory_movements.exists():
            messages.info(request, 'Este código ya tiene una transformación registrada; no se duplicaron movimientos.')
            return redirect('production_batch_detail', pk=existing.pk)
        form = ProductionBatchForm(request.POST, instance=existing)
        input_formset = ProductionInputFormSet(request.POST, prefix='inputs')
        if form.is_valid() and input_formset.is_valid():
            lines = [
                {
                    'product': line.cleaned_data['product'],
                    'quantity': line.cleaned_data['quantity'],
                }
                for line in input_formset.forms
                if line.cleaned_data.get('product')
            ]
            try:
                with transaction.atomic():
                    batch = form.save(commit=False)
                    batch.created_by = request.user
                    batch.save()
                    register_batch_transformation(
                        batch,
                        lines,
                        form.cleaned_data.get('output_product'),
                        form.cleaned_data['output_quantity'],
                        created_by=request.user,
                    )
            except BatchTransformationError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, 'Transformación registrada y trazable en inventario.')
                return redirect('production_batch_detail', pk=batch.pk)
    else:
        form = ProductionBatchForm(initial={
            'started_at': timezone.localtime(),
            'finished_at': timezone.localtime(),
        })
        input_formset = ProductionInputFormSet(prefix='inputs')
    return render(request, 'agriculture/production_batch_form.html', {
        'form': form,
        'input_formset': input_formset,
        'output_products': form.fields.get('output_product').queryset if 'output_product' in form.fields else Product.objects.none(),
    })


@staff_required
def production_batch_detail(request, pk):
    batch = get_object_or_404(
        ProductionBatch.objects.select_related('created_by').prefetch_related('quality_assessments'),
        pk=pk,
    )
    return render(request, 'agriculture/production_batch_detail.html', _production_batch_context(batch))


@staff_required
def quality_assessment_create(request, pk):
    batch = get_object_or_404(ProductionBatch, pk=pk)
    if request.method == 'POST':
        form = QualityAssessmentForm(request.POST)
        if form.is_valid():
            assessment = form.save(commit=False)
            assessment.production_batch = batch
            assessment.save()
            messages.success(request, 'Evaluación de calidad registrada.')
            return redirect('production_batch_detail', pk=batch.pk)
    else:
        form = QualityAssessmentForm(initial={'assessed_on': timezone.localdate()})
    return render(request, 'agriculture/quality_assessment_form.html', {'form': form, 'batch': batch})

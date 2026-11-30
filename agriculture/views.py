from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from agriculture.forms import (
    AgriculturalActivityForm, CropCycleForm, FarmForm, HarvestCreateForm, HarvestInventoryForm, LotForm,
)
from agriculture.models import AgriculturalActivity, CropCycle, Farm, Harvest, Lot
from agriculture.services import (
    HarvestAlreadyRegisteredError,
    HarvestRegistrationError,
    register_harvest_inventory,
)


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

from django.contrib import messages
from django.db.models.deletion import ProtectedError
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from .models import Product
from .forms import ProductForm
from kaboha_finance.decorators import staff_required


@staff_required
def product_list(request):
    products = Product.objects.order_by('-created_at')
    return render(request, 'products/list.html', {'products': products})


@staff_required
def product_create(request):
    if request.method == 'POST':
        form = ProductForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect(reverse('product_list'))
    else:
        form = ProductForm()
    return render(request, 'products/form.html', {'form': form, 'title': 'Nuevo producto'})


@staff_required
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            form.save()
            return redirect(reverse('product_list'))
    else:
        form = ProductForm(instance=product)
    return render(request, 'products/form.html', {'form': form, 'title': 'Editar producto'})


@staff_required
def product_archive(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        if product.active:
            product.active = False
            product.save(update_fields=['active'])
            messages.success(request, f'{product.name} fue archivado. Su historial permanece disponible.')
        else:
            messages.info(request, f'{product.name} ya estaba archivado.')
    return redirect(reverse('product_list'))


@staff_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        try:
            product.delete()
        except ProtectedError:
            messages.error(
                request,
                'No se puede eliminar este producto porque tiene ventas, movimientos de inventario '
                'o registros agrícolas asociados. Desactívalo para conservar el historial.',
            )
        return redirect(reverse('product_list'))
    return render(request, 'confirm_delete.html', {
        'object_name': product.name,
        'cancel_url': reverse('product_list'),
    })

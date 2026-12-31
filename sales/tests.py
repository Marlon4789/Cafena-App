from decimal import Decimal

from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.models import InventoryMovement
from inventory.services import InventoryService
from products.models import Product
from .models import Sale, SaleItem


class SalesTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='sales-staff', password='test-password', is_staff=True)
        self.client.force_login(user)

    def test_sale_calculation_and_metrics(self):
        product = Product.objects.create(
            name='Café Prueba',
            description='Especial',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            is_sellable=True,
            is_stock_tracked=True,
            sale_unit_quantity=500,
            weight_grams=500,
            sale_price=35000,
            production_cost=14000,
            active=True,
        )
        sale = Sale.objects.create(sale_date=timezone.localdate(), customer_name='Cliente Prueba', payment_method='Efectivo')
        sale_item = SaleItem.objects.create(sale=sale, product=product, quantity=2, unit_price=35000)

        self.assertEqual(sale.subtotal(), 70000)
        self.assertEqual(sale.total(), 70000)
        self.assertEqual(sale.quantity_units(), 2)
        self.assertEqual(sale_item.unit_quantity_base_snapshot, Decimal('500.000'))
        self.assertEqual(sale.grams_sold(), 1000)
        self.assertEqual(sale.kilos_sold(), 1)
        self.assertEqual(str(sale), f'Venta {sale.id} - Cliente Prueba ({sale.sale_date})')

    def test_sale_list_page(self):
        Sale.objects.create(sale_date=timezone.localdate(), customer_name='Cliente Test', payment_method='Efectivo')
        response = self.client.get(reverse('sale_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cliente Test')

    def test_sale_form_shows_available_stock_in_commercial_units(self):
        product = Product.objects.create(
            name='Café disponible',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            is_sellable=True,
            is_stock_tracked=True,
            sale_unit_quantity=500,
            weight_grams=500,
            sale_price=35000,
            active=True,
        )
        InventoryService.record_incoming(
            product,
            Decimal('1250'),
            movement_type=InventoryMovement.MovementType.OPENING_BALANCE_IN,
            unit_cost=Decimal('20'),
        )

        response = self.client.get(reverse('sale_create'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '1,25 kg disponibles (2,5 presentaciones)')

    def test_insufficient_stock_explains_real_entry_origins_without_fake_purchase(self):
        product = Product.objects.create(
            name='Café sin existencia',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.PARCHMENT,
            base_unit=Product.BaseUnit.G,
            is_sellable=True,
            is_stock_tracked=True,
            sale_unit_quantity=500,
            sale_price=20000,
            active=True,
        )
        get_response = self.client.get(reverse('sale_create'))
        key = get_response.context['form']['operation_key'].value()

        response = self.client.post(reverse('sale_create'), {
            'operation_key': key,
            'sale_date': '2026-12-30',
            'customer_name': 'Cliente sin stock',
            'payment_method': 'Efectivo',
            'notes': '',
            'items-TOTAL_FORMS': '1',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '1000',
            'items-0-product': product.pk,
            'items-0-quantity': '1',
            'items-0-unit_price': '20000',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'saldo inicial, cosecha, transformación o compra')
        self.assertContains(response, 'No crees una compra ficticia')
        self.assertContains(response, 'Cliente sin stock')
        self.assertEqual(Sale.objects.count(), 0)

    def test_bulk_sale_form_accepts_comma_and_dot_decimal_kg(self):
        from .forms import SaleItemForm

        product = Product.objects.create(
            name='Pergamino a granel formulario',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.PARCHMENT,
            base_unit=Product.BaseUnit.G,
            sale_mode=Product.SaleMode.BULK,
            is_sellable=True,
            is_stock_tracked=True,
            active=True,
        )
        for value in ('13,2', '13.2'):
            with self.subTest(value=value):
                form = SaleItemForm(data={
                    'product': product.pk,
                    'sale_weight_kg': value,
                    'total_amount': '247853',
                })
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data['sale_weight_grams'], Decimal('13200.000'))
                self.assertEqual(form.cleaned_data['quantity'], 1)
                self.assertEqual(form.cleaned_data['unit_price'], 247853)

    def test_historical_sale_item_price_and_quantity_snapshot_survive_product_deactivation(self):
        product = Product.objects.create(
            name='Café Histórico Inactivo',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            sale_unit_quantity=250,
            is_sellable=True,
            is_stock_tracked=True,
            active=True,
            sale_price=18000,
            production_cost=9000,
        )
        sale = Sale.objects.create(
            sale_date=timezone.localdate(),
            customer_name='Cliente histórico',
            payment_method='Efectivo',
        )
        item = SaleItem.objects.create(
            sale=sale,
            product=product,
            quantity=2,
            unit_price=17000,
        )
        original_snapshot = item.unit_quantity_base_snapshot

        product.active = False
        product.save(update_fields=['active'])

        response = self.client.get(reverse('sale_list'))
        item.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cliente histórico')
        self.assertEqual(item.unit_price, 17000)
        self.assertEqual(item.unit_quantity_base_snapshot, original_snapshot)

    def test_sale_item_grams_use_snapshot_after_product_weight_changes(self):
        product = Product.objects.create(
            name='Café Snapshot',
            description='Café molido',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            sale_unit_quantity=250,
            is_sellable=True,
            is_stock_tracked=True,
            weight_grams=250,
            sale_price=Decimal('18000.00'),
            production_cost=9000,
            active=True,
        )
        sale = Sale.objects.create(payment_method='Efectivo')
        item = SaleItem.objects.create(sale=sale, product=product, quantity=3, unit_price=18000)

        self.assertEqual(item.unit_quantity_base_snapshot, Decimal('250.000'))
        self.assertEqual(item.grams_sold(), Decimal('750.000'))

        product.weight_grams = 900
        product.save(update_fields=['weight_grams'])
        item.refresh_from_db()
        self.assertEqual(item.grams_sold(), Decimal('750.000'))
        self.assertEqual(sale.grams_sold(), Decimal('750.000'))

    def test_sale_item_snapshots_commercial_quantity_at_creation(self):
        product = Product.objects.create(
            name='Café Presentación',
            description='Café molido',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            sale_unit_quantity=250,
            is_sellable=True,
            is_stock_tracked=True,
            sale_price=18000,
            production_cost=9000,
        )
        sale = Sale.objects.create(payment_method='Efectivo')
        item = SaleItem.objects.create(sale=sale, product=product, quantity=2, unit_price=18000)

        product.sale_unit_quantity = 500
        product.save(update_fields=['sale_unit_quantity'])
        item.refresh_from_db()
        self.assertEqual(item.unit_quantity_base_snapshot, Decimal('250.000'))
        self.assertEqual(item.grams_sold(), Decimal('500.000'))

    def test_base_unit_cannot_be_changed_after_sales_have_been_snapshotted(self):
        product = Product.objects.create(
            name='Café Unidad Inmutable',
            description='Café molido',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            sale_unit_quantity=250,
            is_sellable=True,
            is_stock_tracked=True,
            sale_price=18000,
            production_cost=9000,
        )
        sale = Sale.objects.create(payment_method='Efectivo')
        SaleItem.objects.create(sale=sale, product=product, quantity=1, unit_price=18000)

        product.base_unit = Product.BaseUnit.ML
        with self.assertRaises(ValidationError):
            product.full_clean()
        with self.assertRaises(ValidationError):
            product.save(update_fields=['base_unit'])

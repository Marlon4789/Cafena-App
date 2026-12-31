from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from expenses.models import Expense, ExpenseCategory
from inventory.models import InventoryMovement
from inventory.services import InventoryService
from products.models import Product


class InventoryFlowViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            username='inventory-manager', password='test-password', is_staff=True,
        )
        self.other_user = User.objects.create_user(username='regular-user', password='test-password')
        self.client.force_login(self.staff)
        category = ExpenseCategory.objects.create(name='Compras agrícolas')
        self.expense = Expense.objects.create(
            category=category, description='Compra de abono', amount=1000,
        )
        self.product = Product.objects.create(
            name='Abono operativo',
            item_type=Product.ItemType.AGRICULTURAL_INPUT,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
            active=True,
        )

    def _form_key(self, url, form_name):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.context['form'][form_name].value()

    def test_inventory_and_write_views_require_staff(self):
        urls = (
            reverse('inventory_list'),
            reverse('inventory_purchase_create'),
            reverse('inventory_adjustment_create'),
        )
        self.client.force_login(self.other_user)
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('login'), response.url)

        self.client.logout()
        response = self.client.get(reverse('inventory_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_list_shows_operational_stock_and_movements(self):
        InventoryService.record_incoming(
            self.product, Decimal('250'),
            movement_type=InventoryMovement.MovementType.OPENING_BALANCE_IN,
            unit_cost=Decimal('2'),
            created_by=self.staff,
        )

        response = self.client.get(reverse('inventory_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Abono operativo')
        self.assertContains(response, '250 g')
        self.assertEqual(response.context['stock_rows'][0]['quantity'], Decimal('250.000'))
        self.assertEqual(response.context['movements'].count(), 1)

    def test_purchase_form_creates_one_costed_entry_and_replay_is_idempotent(self):
        url = reverse('inventory_purchase_create')
        key = self._form_key(url, 'operation_key')
        payload = {
            'operation_key': key,
            'expense': self.expense.pk,
            'product': self.product.pk,
            'quantity': '500.000',
            'cost': '750.00',
            'notes': 'Compra de prueba',
        }

        first = self.client.post(url, payload)
        second = self.client.post(url, payload)

        self.assertRedirects(first, reverse('inventory_list'))
        self.assertRedirects(second, reverse('inventory_list'))
        purchases = InventoryMovement.objects.filter(
            movement_type=InventoryMovement.MovementType.PURCHASE_IN,
        )
        self.assertEqual(purchases.count(), 1)
        self.assertEqual(purchases.get().unit_cost, Decimal('1.50000000'))
        self.assertEqual(InventoryService.get_stock(self.product), Decimal('500.000'))
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.amount, 1000)

    def test_purchase_cannot_exceed_existing_expense_balance(self):
        url = reverse('inventory_purchase_create')
        key = self._form_key(url, 'operation_key')
        response = self.client.post(url, {
            'operation_key': key,
            'expense': self.expense.pk,
            'product': self.product.pk,
            'quantity': '100.000',
            'cost': '1001.00',
            'notes': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertFalse(InventoryMovement.objects.exists())

    def test_purchase_without_existing_expense_creates_one_linked_expense(self):
        url = reverse('inventory_purchase_create')
        key = self._form_key(url, 'operation_key')
        response = self.client.post(url, {
            'operation_key': key,
            'expense': '',
            'product': self.product.pk,
            'quantity': '100.000',
            'cost': '300',
            'purchase_date': '2026-12-30',
            'notes': 'Compra creada desde el flujo simplificado',
        })

        self.assertRedirects(response, reverse('inventory_list'))
        movement = InventoryMovement.objects.get(operation_key=key)
        self.assertIsNotNone(movement.expense)
        self.assertEqual(movement.expense.amount, 300)
        self.assertEqual(movement.expense.date.isoformat(), '2026-12-30')
        self.assertEqual(movement.expense.inventory_movements.count(), 1)

    def test_purchase_rejects_fractional_pesos_before_creating_expense(self):
        url = reverse('inventory_purchase_create')
        key = self._form_key(url, 'operation_key')
        response = self.client.post(url, {
            'operation_key': key,
            'expense': '',
            'product': self.product.pk,
            'quantity': '100.000',
            'cost': '300.50',
            'purchase_date': '2026-12-30',
            'notes': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn('pesos colombianos completos', response.context['form']['cost'].errors[0])
        self.assertFalse(InventoryMovement.objects.exists())
        self.assertEqual(Expense.objects.count(), 1)

    def test_positive_adjustment_is_idempotent(self):
        url = reverse('inventory_adjustment_create')
        key = self._form_key(url, 'operation_key')
        payload = {
            'operation_key': key,
            'product': self.product.pk,
            'movement_type': InventoryMovement.MovementType.ADJUSTMENT_IN,
            'quantity': '10.000',
            'unit_cost': '2.00',
            'reason': 'Conteo físico sobrante',
            'notes': 'Verificado',
        }

        self.client.post(url, payload)
        self.client.post(url, payload)

        adjustments = InventoryMovement.objects.filter(
            movement_type=InventoryMovement.MovementType.ADJUSTMENT_IN,
        )
        self.assertEqual(adjustments.count(), 1)
        self.assertEqual(InventoryService.get_stock(self.product), Decimal('10.000'))

    def test_negative_adjustment_spanning_fifo_layers_is_idempotent(self):
        for quantity, cost in (('5', '2'), ('5', '3')):
            InventoryService.record_incoming(
                self.product, Decimal(quantity),
                movement_type=InventoryMovement.MovementType.OPENING_BALANCE_IN,
                unit_cost=Decimal(cost),
            )
        url = reverse('inventory_adjustment_create')
        key = self._form_key(url, 'operation_key')
        payload = {
            'operation_key': key,
            'product': self.product.pk,
            'movement_type': InventoryMovement.MovementType.ADJUSTMENT_OUT,
            'quantity': '8.000',
            'unit_cost': '',
            'reason': 'Merma verificada',
            'notes': 'Ajuste de prueba',
        }

        first = self.client.post(url, payload)
        second = self.client.post(url, payload)

        self.assertRedirects(first, reverse('inventory_list'))
        self.assertRedirects(second, reverse('inventory_list'))
        outputs = InventoryMovement.objects.filter(
            movement_type=InventoryMovement.MovementType.ADJUSTMENT_OUT,
        )
        self.assertEqual(outputs.count(), 2)
        self.assertEqual(sum((row.quantity for row in outputs), Decimal('0')), Decimal('8.000'))
        self.assertEqual(InventoryService.get_stock(self.product), Decimal('2.000'))

    def test_negative_adjustment_requires_stock_and_does_not_write_partial_rows(self):
        url = reverse('inventory_adjustment_create')
        key = self._form_key(url, 'operation_key')
        response = self.client.post(url, {
            'operation_key': key,
            'product': self.product.pk,
            'movement_type': InventoryMovement.MovementType.ADJUSTMENT_OUT,
            'quantity': '1.000',
            'unit_cost': '',
            'reason': 'Corrección verificada',
            'notes': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertFalse(InventoryMovement.objects.exists())

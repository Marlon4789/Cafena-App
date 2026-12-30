from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from agriculture.models import AgriculturalActivity, CropCycle, Farm, Lot, ProductionBatch
from expenses.models import Expense, ExpenseCategory
from products.models import Product
from sales.models import Sale, SaleItem


class CafenaAccessControlTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            username='authorized-staff', password='test-password', is_staff=True,
        )
        self.regular = User.objects.create_user(
            username='regular-farmer', password='test-password',
        )
        farm = Farm.objects.create(owner=self.regular, name='Finca privada')
        lot = Lot.objects.create(farm=farm, code='SEC-01', name='Lote privado', area_ha=Decimal('1.0000'))
        cycle = CropCycle.objects.create(
            lot=lot, cycle_type=CropCycle.CycleType.NEW, start_date=date(2025, 1, 1),
        )
        self.activity = AgriculturalActivity.objects.create(
            crop_cycle=cycle,
            activity_type=AgriculturalActivity.ActivityType.FERTILIZATION,
            performed_on=date(2025, 2, 1),
        )
        self.product = Product.objects.create(
            name='Café de seguridad',
            item_type=Product.ItemType.COFFEE,
            coffee_stage=Product.CoffeeStage.GROUND,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
            is_sellable=True,
            sale_unit_quantity=Decimal('500'),
            sale_price=Decimal('20000'),
        )
        sale = Sale.objects.create(payment_method='Efectivo')
        self.sale_item = SaleItem.objects.create(sale=sale, product=self.product, quantity=1, unit_price=20000)
        category = ExpenseCategory.objects.create(name='Seguridad')
        self.expense = Expense.objects.create(category=category, amount=1000, description='Gasto privado')
        self.batch = ProductionBatch.objects.create(
            code='SEC-PB-001', process_type=ProductionBatch.ProcessType.OTHER,
            started_at='2025-02-01T08:00:00Z',
        )

    def staff_urls(self):
        return [
            reverse('dashboard_home'),
            reverse('product_list'),
            reverse('sale_list'),
            reverse('expense_list'),
            reverse('inventory_list'),
            reverse('production_batch_list'),
        ]

    def staff_post_urls(self):
        return [
            reverse('product_create'),
            reverse('sale_create'),
            reverse('expense_create'),
            reverse('inventory_adjustment_create'),
            reverse('production_batch_create'),
            reverse('activity_input_create', args=[self.activity.pk]),
        ]

    def test_login_and_logout_are_available_from_cafena(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Iniciar sesión')

        response = self.client.post(reverse('login'), {
            'username': self.staff.username,
            'password': 'test-password',
        })
        self.assertRedirects(response, reverse('dashboard_home'))

        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('login'))

    def test_anonymous_and_regular_users_cannot_query_or_post_global_modules(self):
        for user in (None, self.regular):
            if user is None:
                self.client.logout()
            else:
                self.client.force_login(user)
            for url in self.staff_urls() + self.staff_post_urls():
                with self.subTest(user=user, url=url):
                    response = self.client.get(url) if url in self.staff_urls() else self.client.post(url, {})
                    self.assertEqual(response.status_code, 302)
                    self.assertIn(reverse('login'), response.url)

    def test_direct_id_routes_are_restricted_before_object_data_is_read(self):
        protected_id_urls = [
            reverse('product_edit', args=[self.product.pk]),
            reverse('product_delete', args=[self.product.pk]),
            reverse('sale_edit', args=[self.sale_item.sale.pk]),
            reverse('sale_delete', args=[self.sale_item.sale.pk]),
            reverse('expense_edit', args=[self.expense.pk]),
            reverse('expense_delete', args=[self.expense.pk]),
            reverse('production_batch_detail', args=[self.batch.pk]),
            reverse('quality_assessment_create', args=[self.batch.pk]),
        ]
        self.client.force_login(self.regular)
        for url in protected_id_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 302)

    def test_regular_farmer_keeps_owner_scoped_agriculture_without_inventory_consumption_access(self):
        self.client.force_login(self.regular)
        self.assertEqual(self.client.get(reverse('farm_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('activity_detail', args=[self.activity.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse('activity_detail', args=[self.activity.pk])), 'reservado al personal autorizado')
        response = self.client.post(reverse('activity_input_create', args=[self.activity.pk]), {})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

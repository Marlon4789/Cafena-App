from datetime import date, datetime, timezone as datetime_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from agriculture.models import ActivityInput, ActivityLabor, AgriculturalActivity, CropCycle, Farm, Lot
from inventory.models import InventoryMovement
from inventory.services import InventoryService
from products.models import Product


class ActivityFlowViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username='activity-owner', password='test-password', is_staff=True)
        self.other = User.objects.create_user(username='activity-other', password='test-password')
        farm = Farm.objects.create(owner=self.owner, name='Finca flujo')
        lot = Lot.objects.create(farm=farm, code='F-01', name='Lote flujo', area_ha=Decimal('1.0000'))
        cycle = CropCycle.objects.create(
            lot=lot, cycle_type=CropCycle.CycleType.NEW, start_date=date(2025, 1, 1),
        )
        self.activity = AgriculturalActivity.objects.create(
            crop_cycle=cycle,
            activity_type=AgriculturalActivity.ActivityType.FERTILIZATION,
            performed_on=date(2025, 3, 10),
            notes='Aplicación de prueba',
        )
        self.foreign_farm = Farm.objects.create(owner=self.other, name='Finca ajena')
        foreign_lot = Lot.objects.create(
            farm=self.foreign_farm, code='X-01', name='Lote ajeno', area_ha=Decimal('1.0000'),
        )
        foreign_cycle = CropCycle.objects.create(
            lot=foreign_lot, cycle_type=CropCycle.CycleType.NEW, start_date=date(2025, 1, 1),
        )
        self.foreign_activity = AgriculturalActivity.objects.create(
            crop_cycle=foreign_cycle,
            activity_type=AgriculturalActivity.ActivityType.WEEDING,
            performed_on=date(2025, 3, 10),
        )
        self.product = Product.objects.create(
            name='Fertilizante flujo',
            item_type=Product.ItemType.AGRICULTURAL_INPUT,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
        )
        self.receipt = InventoryService.record_incoming(
            self.product,
            Decimal('100'),
            movement_type=InventoryMovement.MovementType.OPENING_BALANCE_IN,
            unit_cost=Decimal('2.50'),
            occurred_at=datetime(2025, 1, 1, tzinfo=datetime_timezone.utc),
        )
        self.client.force_login(self.owner)

    def input_payload(self, operation_key, quantity='10'):
        return {
            'operation_key': operation_key,
            'product': self.product.pk,
            'quantity': quantity,
            'notes': 'Aplicado en el lote',
        }

    def labor_payload(self, operation_key):
        return {
            'operation_key': operation_key,
            'worker_name': 'María García',
            'hours': '4.00',
            'hourly_rate': '7500.00',
            'notes': 'Jornada de aplicación',
        }

    def test_detail_is_owner_scoped_and_exposes_cost_workflow(self):
        response = self.client.get(reverse('activity_detail', args=[self.activity.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Registrar insumo')
        self.assertContains(response, 'Registrar mano de obra')
        self.assertContains(response, 'Costo total')
        self.assertEqual(response.context['activity'], self.activity)

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('activity_detail', args=[self.activity.pk])).status_code, 404)

    def test_anonymous_users_cannot_access_or_post_activity_flow(self):
        self.client.logout()
        for name, method in (
            ('activity_detail', 'get'),
            ('activity_input_create', 'post'),
            ('activity_labor_create', 'post'),
        ):
            url = reverse(name, args=[self.activity.pk])
            response = getattr(self.client, method)(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse('login'), response.url)

    def test_input_post_uses_integrated_consumption_and_is_idempotent(self):
        detail = self.client.get(reverse('activity_detail', args=[self.activity.pk]))
        operation_key = detail.context['input_form']['operation_key'].value()
        url = reverse('activity_input_create', args=[self.activity.pk])

        first = self.client.post(url, self.input_payload(operation_key))
        second = self.client.post(url, self.input_payload(operation_key))

        self.assertRedirects(first, reverse('activity_detail', args=[self.activity.pk]))
        self.assertRedirects(second, reverse('activity_detail', args=[self.activity.pk]))
        self.assertEqual(ActivityInput.objects.filter(activity=self.activity).count(), 1)
        self.assertEqual(
            InventoryMovement.objects.filter(
                activity_input__activity=self.activity,
                movement_type=InventoryMovement.MovementType.AGRICULTURAL_CONSUMPTION_OUT,
            ).count(),
            1,
        )
        self.assertEqual(InventoryService.get_stock(self.product), Decimal('90.000'))

    def test_input_form_rejects_insufficient_stock_without_writes(self):
        detail = self.client.get(reverse('activity_detail', args=[self.activity.pk]))
        operation_key = detail.context['input_form']['operation_key'].value()
        response = self.client.post(
            reverse('activity_input_create', args=[self.activity.pk]),
            self.input_payload(operation_key, quantity='101'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['input_form'].non_field_errors())
        self.assertFalse(ActivityInput.objects.exists())
        self.assertEqual(InventoryService.get_stock(self.product), Decimal('100.000'))

    def test_labor_post_is_idempotent_and_appears_in_cost(self):
        detail = self.client.get(reverse('activity_detail', args=[self.activity.pk]))
        operation_key = detail.context['labor_form']['operation_key'].value()
        url = reverse('activity_labor_create', args=[self.activity.pk])

        first = self.client.post(url, self.labor_payload(operation_key))
        second = self.client.post(url, self.labor_payload(operation_key))

        self.assertRedirects(first, reverse('activity_detail', args=[self.activity.pk]))
        self.assertRedirects(second, reverse('activity_detail', args=[self.activity.pk]))
        self.assertEqual(ActivityLabor.objects.filter(activity=self.activity).count(), 1)
        response = self.client.get(reverse('activity_detail', args=[self.activity.pk]))
        self.assertContains(response, '$30.000 COP')

    def test_foreign_activity_cannot_receive_input_or_labor(self):
        for name in ('activity_input_create', 'activity_labor_create'):
            with self.subTest(name=name):
                response = self.client.post(reverse(name, args=[self.foreign_activity.pk]), {})
                self.assertEqual(response.status_code, 404)

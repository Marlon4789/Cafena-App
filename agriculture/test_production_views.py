from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from agriculture.models import CropCycle, Farm, Lot, ProductionBatch
from inventory.models import InventoryMovement
from inventory.services import InventoryService
from products.models import Product


class ProductionViewsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='production-staff', password='test-password', is_staff=True,
        )
        self.regular_user = get_user_model().objects.create_user(
            username='production-regular', password='test-password',
        )
        farm = Farm.objects.create(owner=self.regular_user, name='Finca trazable')
        lot = Lot.objects.create(farm=farm, code='P-01', name='Lote producción', area_ha=Decimal('1.0000'))
        self.cycle = CropCycle.objects.create(
            lot=lot, cycle_type=CropCycle.CycleType.NEW, start_date=date(2025, 1, 1),
        )
        self.cherry = self.make_product('Café cereza', Product.CoffeeStage.CHERRY)
        self.parchment = self.make_product('Café pergamino', Product.CoffeeStage.PARCHMENT)
        InventoryService.record_incoming(
            self.cherry,
            2000,
            movement_type=InventoryMovement.MovementType.OPENING_BALANCE_IN,
            unit_cost=Decimal('2'),
        )

    def make_product(self, name, stage):
        return Product.objects.create(
            name=name,
            item_type=Product.ItemType.COFFEE,
            coffee_stage=stage,
            base_unit=Product.BaseUnit.G,
            is_stock_tracked=True,
        )

    def post_data(self, code='PB-VIEW-001'):
        return {
            'code': code,
            'process_type': ProductionBatch.ProcessType.BENEFIT,
            'started_at': '2025-10-01T08:00',
            'finished_at': '2025-10-01T12:00',
            'output_product': self.parchment.pk,
            'output_quantity': '500.000',
            'notes': 'Transformación de prueba',
            'inputs-TOTAL_FORMS': '1',
            'inputs-INITIAL_FORMS': '0',
            'inputs-MIN_NUM_FORMS': '0',
            'inputs-MAX_NUM_FORMS': '20',
            'inputs-0-product': self.cherry.pk,
            'inputs-0-quantity': '1000.000',
        }

    def test_production_routes_are_staff_only(self):
        self.client.force_login(self.regular_user)

        response = self.client.get(reverse('production_batch_list'))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_staff_can_register_transformation_and_replay_code_without_duplicate_movements(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse('production_batch_create'), self.post_data())

        batch = ProductionBatch.objects.get(code='PB-VIEW-001')
        self.assertRedirects(response, reverse('production_batch_detail', args=[batch.pk]))
        self.assertEqual(batch.inventory_movements.count(), 2)
        self.assertEqual(batch.inventory_movements.filter(movement_type='TRANSFORMATION_IN').count(), 1)
        self.assertEqual(InventoryService.get_stock(self.cherry), Decimal('1000.000'))
        self.assertEqual(InventoryService.get_stock(self.parchment), Decimal('500.000'))

        replay = self.client.post(reverse('production_batch_create'), self.post_data())

        self.assertRedirects(replay, reverse('production_batch_detail', args=[batch.pk]))
        self.assertEqual(ProductionBatch.objects.filter(code='PB-VIEW-001').count(), 1)
        self.assertEqual(batch.inventory_movements.count(), 2)

    def test_staff_can_consult_batch_cost_and_record_quality(self):
        self.client.force_login(self.user)
        self.client.post(reverse('production_batch_create'), self.post_data('PB-VIEW-002'))
        batch = ProductionBatch.objects.get(code='PB-VIEW-002')

        detail = self.client.get(reverse('production_batch_detail', args=[batch.pk]))

        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Costo de entradas')
        self.assertContains(detail, 'Café pergamino')

        response = self.client.post(reverse('quality_assessment_create', args=[batch.pk]), {
            'assessed_on': '2025-10-02',
            'factor': '1.0000',
            'moisture_pct': '11.50',
            'defects_pct': '2.00',
            'broca_pct': '0.50',
            'score': '84.5000',
            'notes': 'Control de prueba',
        })

        self.assertRedirects(response, reverse('production_batch_detail', args=[batch.pk]))
        self.assertEqual(batch.quality_assessments.count(), 1)

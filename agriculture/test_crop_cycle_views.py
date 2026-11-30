from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from agriculture.forms import CropCycleForm
from agriculture.models import CropCycle, Farm, Lot


class CropCycleViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='farmer', password='test-password')
        self.other = User.objects.create_user(username='neighbor', password='test-password')
        self.farm = Farm.objects.create(owner=self.user, name='Mi finca')
        self.foreign_farm = Farm.objects.create(owner=self.other, name='Finca ajena')
        self.lot = self.make_lot(self.farm, 'L-01')
        self.second_lot = self.make_lot(self.farm, 'L-02')
        self.foreign_lot = self.make_lot(self.foreign_farm, 'X-01')
        self.cycle = self.make_cycle(self.lot, date(2024, 1, 1), date(2024, 12, 31))
        self.open_cycle = self.make_cycle(self.second_lot, date(2025, 1, 1))
        self.foreign_cycle = self.make_cycle(self.foreign_lot, date(2025, 1, 1))
        self.client.force_login(self.user)

    def make_lot(self, farm, code):
        return Lot.objects.create(farm=farm, code=code, name=f'Lote {code}', area_ha=Decimal('1.0000'))

    def make_cycle(self, lot, start, end=None):
        return CropCycle.objects.create(lot=lot, cycle_type=CropCycle.CycleType.NEW, start_date=start, end_date=end)

    def payload(self, **overrides):
        data = {'lot': self.lot.pk, 'cycle_type': CropCycle.CycleType.RENEWAL, 'start_date': '2025-03-01'}
        data.update(overrides)
        return data

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        for url in (
            reverse('crop_cycle_list'), reverse('crop_cycle_create'), reverse('crop_cycle_edit', args=[self.cycle.pk]),
        ):
            with self.subTest(url=url):
                self.assertRedirects(
                    self.client.get(url), f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False,
                )

    def test_user_lists_only_own_cycles_with_their_state(self):
        response = self.client.get(reverse('crop_cycle_list'))

        self.assertEqual(set(response.context['cycles']), {self.cycle, self.open_cycle})
        self.assertNotContains(response, 'X-01')
        self.assertContains(response, 'Cerrado')
        self.assertContains(response, 'Abierto')

    def test_lot_choices_are_limited_to_own_lots_and_owner_is_not_a_field(self):
        form = CropCycleForm(user=self.user)

        self.assertEqual(set(form.fields['lot'].queryset), {self.lot, self.second_lot})
        self.assertNotIn('owner', form.fields)

    def test_user_can_create_a_cycle_linked_to_the_selected_lot(self):
        response = self.client.post(reverse('crop_cycle_create'), self.payload(planted_tree_count='2500'))

        self.assertRedirects(response, reverse('crop_cycle_list'))
        cycle = CropCycle.objects.get(start_date=date(2025, 3, 1))
        self.assertEqual((cycle.lot, cycle.cycle_type, cycle.planted_tree_count), (self.lot, 'RENEWAL', 2500))
        self.assertIsNone(cycle.end_date)

    def test_creating_a_cycle_in_a_foreign_lot_is_rejected(self):
        response = self.client.post(reverse('crop_cycle_create'), self.payload(lot=self.foreign_lot.pk))

        self.assertEqual(response.status_code, 200)
        self.assertIn('lot', response.context['form'].errors)
        self.assertEqual(CropCycle.objects.filter(lot=self.foreign_lot).count(), 1)

    def test_user_can_edit_an_own_cycle(self):
        response = self.client.post(
            reverse('crop_cycle_edit', args=[self.cycle.pk]),
            self.payload(start_date='2024-02-01', end_date='2024-12-31', notes='Ajustado'),
        )

        self.assertRedirects(response, reverse('crop_cycle_list'))
        self.cycle.refresh_from_db()
        self.assertEqual((self.cycle.start_date, self.cycle.notes), (date(2024, 2, 1), 'Ajustado'))

    def test_foreign_cycle_returns_404(self):
        url = reverse('crop_cycle_edit', args=[self.foreign_cycle.pk])

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.payload(lot=self.foreign_lot.pk)).status_code, 404)
        self.foreign_cycle.refresh_from_db()
        self.assertEqual(self.foreign_cycle.cycle_type, 'NEW')

    def test_editing_cannot_move_a_cycle_to_another_lot(self):
        for lot in (self.second_lot, self.foreign_lot):
            with self.subTest(lot=lot.code):
                self.client.post(
                    reverse('crop_cycle_edit', args=[self.cycle.pk]),
                    self.payload(lot=lot.pk, start_date='2024-01-01', end_date='2024-12-31'),
                )
                self.cycle.refresh_from_db()
                self.assertEqual(self.cycle.lot, self.lot)

    def test_end_date_cannot_precede_start_date(self):
        response = self.client.post(
            reverse('crop_cycle_create'), self.payload(start_date='2025-03-01', end_date='2025-02-01'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('end_date', response.context['form'].errors)
        self.assertFalse(CropCycle.objects.filter(start_date=date(2025, 3, 1)).exists())

    def test_planted_tree_count_must_be_positive_and_data_is_kept(self):
        response = self.client.post(reverse('crop_cycle_create'), self.payload(planted_tree_count='0', notes='Conservar'))

        self.assertIn('planted_tree_count', response.context['form'].errors)
        self.assertContains(response, 'Conservar')

    def test_only_one_open_cycle_is_allowed_per_lot(self):
        response = self.client.post(reverse('crop_cycle_create'), self.payload(lot=self.second_lot.pk))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertEqual(CropCycle.objects.filter(lot=self.second_lot).count(), 1)

    def test_a_closed_cycle_allows_a_new_open_one_in_the_same_lot(self):
        response = self.client.post(reverse('crop_cycle_create'), self.payload(lot=self.lot.pk))

        self.assertRedirects(response, reverse('crop_cycle_list'))
        self.assertEqual(CropCycle.objects.filter(lot=self.lot, end_date__isnull=True).count(), 1)

    def test_setting_the_end_date_closes_the_cycle_and_reopening_respects_the_open_cycle_rule(self):
        edit_url = reverse('crop_cycle_edit', args=[self.open_cycle.pk])
        self.client.post(edit_url, self.payload(lot=self.second_lot.pk, start_date='2025-01-01', end_date='2025-06-30'))
        self.open_cycle.refresh_from_db()
        self.assertEqual(self.open_cycle.end_date, date(2025, 6, 30))

        self.make_cycle(self.second_lot, date(2025, 7, 1))
        response = self.client.post(
            edit_url, self.payload(lot=self.second_lot.pk, start_date='2025-01-01', end_date=''),
        )

        self.assertEqual(response.status_code, 200)
        self.open_cycle.refresh_from_db()
        self.assertEqual(self.open_cycle.end_date, date(2025, 6, 30))

    def test_user_without_lots_is_asked_to_create_one_first(self):
        self.client.force_login(get_user_model().objects.create_user(username='newbie', password='test-password'))

        response = self.client.get(reverse('crop_cycle_create'))

        self.assertContains(response, 'Primero registra un lote')
        self.assertContains(response, reverse('lot_create'))

    def test_cycle_deletion_is_not_available(self):
        with self.assertRaises(NoReverseMatch):
            reverse('crop_cycle_delete', args=[self.cycle.pk])
        self.assertEqual(self.client.post(f'/agriculture/cycles/{self.cycle.pk}/delete/').status_code, 404)
        self.assertTrue(CropCycle.objects.filter(pk=self.cycle.pk).exists())

    def test_menu_entry_is_only_shown_to_authenticated_users(self):
        self.assertContains(self.client.get(reverse('crop_cycle_list')), f'href="{reverse("crop_cycle_list")}">Ciclos<')

        self.client.logout()
        self.assertNotContains(self.client.get(reverse('dashboard_home')), f'href="{reverse("crop_cycle_list")}"')

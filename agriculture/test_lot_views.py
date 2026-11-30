from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from agriculture.forms import LotForm
from agriculture.models import Farm, Lot


class LotViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='farmer', password='test-password')
        self.other = User.objects.create_user(username='neighbor', password='test-password')
        self.farm = Farm.objects.create(owner=self.user, name='Mi finca')
        self.second_farm = Farm.objects.create(owner=self.user, name='Mi segunda finca')
        self.foreign_farm = Farm.objects.create(owner=self.other, name='Finca ajena')
        self.lot = self.make_lot(self.farm, 'L-01', 'Lote propio')
        self.foreign_lot = self.make_lot(self.foreign_farm, 'X-01', 'Lote ajeno')
        self.client.force_login(self.user)

    def make_lot(self, farm, code, name):
        return Lot.objects.create(farm=farm, code=code, name=name, area_ha=Decimal('1.5000'))

    def payload(self, **overrides):
        data = {
            'farm': self.farm.pk, 'code': 'L-02', 'name': 'Lote nuevo', 'area_ha': '2.0000', 'status': Lot.Status.ACTIVE,
        }
        data.update(overrides)
        return data

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        for url in (reverse('lot_list'), reverse('lot_create'), reverse('lot_edit', args=[self.lot.pk])):
            with self.subTest(url=url):
                self.assertRedirects(
                    self.client.get(url), f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False,
                )

    def test_user_lists_only_lots_of_own_farms(self):
        response = self.client.get(reverse('lot_list'))

        self.assertEqual(list(response.context['lots']), [self.lot])
        self.assertContains(response, 'Lote propio')
        self.assertNotContains(response, 'Lote ajeno')

    def test_farm_choices_are_limited_to_own_farms_and_owner_is_not_a_field(self):
        form = LotForm(user=self.user)

        self.assertEqual(set(form.fields['farm'].queryset), {self.farm, self.second_farm})
        self.assertNotIn('owner', form.fields)

    def test_user_can_create_a_lot_in_an_own_farm(self):
        response = self.client.post(reverse('lot_create'), self.payload(current_tree_count='1200'))

        self.assertRedirects(response, reverse('lot_list'))
        lot = Lot.objects.get(code='L-02')
        self.assertEqual((lot.farm, lot.area_ha, lot.current_tree_count), (self.farm, Decimal('2.0000'), 1200))

    def test_creating_a_lot_in_a_foreign_farm_is_rejected(self):
        response = self.client.post(reverse('lot_create'), self.payload(farm=self.foreign_farm.pk))

        self.assertEqual(response.status_code, 200)
        self.assertIn('farm', response.context['form'].errors)
        self.assertFalse(Lot.objects.filter(code='L-02').exists())

    def test_user_can_edit_an_own_lot(self):
        response = self.client.post(
            reverse('lot_edit', args=[self.lot.pk]),
            self.payload(code='L-01', name='Lote renombrado', status=Lot.Status.FALLOW),
        )

        self.assertRedirects(response, reverse('lot_list'))
        self.lot.refresh_from_db()
        self.assertEqual((self.lot.name, self.lot.status), ('Lote renombrado', Lot.Status.FALLOW))

    def test_editing_a_foreign_lot_returns_404(self):
        url = reverse('lot_edit', args=[self.foreign_lot.pk])

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.payload(farm=self.foreign_farm.pk)).status_code, 404)
        self.foreign_lot.refresh_from_db()
        self.assertEqual(self.foreign_lot.name, 'Lote ajeno')

    def test_editing_cannot_move_a_lot_to_another_farm(self):
        for farm in (self.second_farm, self.foreign_farm):
            with self.subTest(farm=farm.name):
                self.client.post(
                    reverse('lot_edit', args=[self.lot.pk]), self.payload(farm=farm.pk, code='L-01'),
                )
                self.lot.refresh_from_db()
                self.assertEqual(self.lot.farm, self.farm)

    def test_invalid_values_are_rejected_and_keep_the_entered_data(self):
        for field, value in (('area_ha', '0'), ('area_ha', '-1'), ('current_tree_count', '0')):
            with self.subTest(field=field, value=value):
                response = self.client.post(reverse('lot_create'), self.payload(**{field: value}))

                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context['form'].errors)
                self.assertContains(response, 'Lote nuevo')
        self.assertFalse(Lot.objects.filter(code='L-02').exists())

    def test_code_must_be_unique_within_a_farm_but_not_across_farms(self):
        duplicate = self.client.post(reverse('lot_create'), self.payload(code='L-01'))
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(Lot.objects.filter(farm=self.farm, code='L-01').count(), 1)

        self.client.post(reverse('lot_create'), self.payload(code='L-01', farm=self.second_farm.pk))
        self.assertTrue(Lot.objects.filter(farm=self.second_farm, code='L-01').exists())

    def test_user_without_farms_is_asked_to_create_one_first(self):
        self.client.force_login(get_user_model().objects.create_user(username='newbie', password='test-password'))

        response = self.client.get(reverse('lot_create'))

        self.assertContains(response, 'Primero registra una finca')
        self.assertContains(response, reverse('farm_create'))

    def test_lot_deletion_is_not_available(self):
        with self.assertRaises(NoReverseMatch):
            reverse('lot_delete', args=[self.lot.pk])
        self.assertEqual(self.client.post(f'/agriculture/lots/{self.lot.pk}/delete/').status_code, 404)
        self.assertTrue(Lot.objects.filter(pk=self.lot.pk).exists())

    def test_menu_entry_is_only_shown_to_authenticated_users(self):
        self.assertContains(self.client.get(reverse('lot_list')), f'href="{reverse("lot_list")}">Lotes<')

        self.client.logout()
        self.assertNotContains(self.client.get(reverse('dashboard_home')), f'href="{reverse("lot_list")}"')

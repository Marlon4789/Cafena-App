from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from agriculture.forms import AgriculturalActivityForm
from agriculture.models import AgriculturalActivity, CropCycle, Farm, Lot

Type = AgriculturalActivity.ActivityType


class ActivityViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='farmer', password='test-password')
        self.other = User.objects.create_user(username='neighbor', password='test-password')
        self.cycle = self.make_cycle(self.user, 'Mi finca', 'L-01')
        self.second_cycle = self.make_cycle(self.user, 'Mi segunda finca', 'L-02')
        self.foreign_cycle = self.make_cycle(self.other, 'Finca ajena', 'X-01')
        self.activity = self.make_activity(self.cycle, Type.PRUNING, 'Poda propia')
        self.foreign_activity = self.make_activity(self.foreign_cycle, Type.WEEDING, 'Deshierbe ajeno')
        self.client.force_login(self.user)

    def make_cycle(self, owner, farm_name, lot_code):
        farm = Farm.objects.create(owner=owner, name=farm_name)
        lot = Lot.objects.create(farm=farm, code=lot_code, name=f'Lote {lot_code}', area_ha=Decimal('1.0000'))
        return CropCycle.objects.create(lot=lot, cycle_type=CropCycle.CycleType.NEW, start_date=date(2025, 1, 1))

    def make_activity(self, cycle, activity_type, notes):
        return AgriculturalActivity.objects.create(
            crop_cycle=cycle, activity_type=activity_type, performed_on=date(2025, 3, 10), notes=notes,
        )

    def payload(self, **overrides):
        data = {'crop_cycle': self.cycle.pk, 'activity_type': Type.FERTILIZATION, 'performed_on': '2025-04-01'}
        data.update(overrides)
        return data

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        for url in (
            reverse('activity_list'), reverse('activity_create'), reverse('activity_edit', args=[self.activity.pk]),
        ):
            with self.subTest(url=url):
                self.assertRedirects(
                    self.client.get(url), f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False,
                )

    def test_user_lists_only_own_activities(self):
        response = self.client.get(reverse('activity_list'))

        self.assertEqual(list(response.context['activities']), [self.activity])
        self.assertContains(response, 'Poda propia')
        self.assertNotContains(response, 'Deshierbe ajeno')

    def test_form_offers_only_own_cycles_and_no_owner_or_user_fields(self):
        form = AgriculturalActivityForm(user=self.user)

        self.assertEqual(set(form.fields['crop_cycle'].queryset), {self.cycle, self.second_cycle})
        self.assertNotIn('owner', form.fields)
        self.assertNotIn('responsible', form.fields)

    def test_form_uses_the_model_activity_type_choices(self):
        form = AgriculturalActivityForm(user=self.user)

        offered = [value for value, _ in form.fields['activity_type'].choices if value]
        self.assertEqual(offered, list(Type.values))

    def test_user_can_create_an_activity_linked_to_the_selected_cycle(self):
        response = self.client.post(reverse('activity_create'), self.payload(notes='Primera aplicación'))

        self.assertRedirects(response, reverse('activity_list'))
        activity = AgriculturalActivity.objects.get(performed_on=date(2025, 4, 1))
        self.assertEqual((activity.crop_cycle, activity.activity_type, activity.notes), (
            self.cycle, Type.FERTILIZATION, 'Primera aplicación',
        ))
        self.assertIsNone(activity.responsible)

    def test_creating_an_activity_in_a_foreign_cycle_is_rejected(self):
        response = self.client.post(reverse('activity_create'), self.payload(crop_cycle=self.foreign_cycle.pk))

        self.assertEqual(response.status_code, 200)
        self.assertIn('crop_cycle', response.context['form'].errors)
        self.assertEqual(AgriculturalActivity.objects.filter(crop_cycle=self.foreign_cycle).count(), 1)

    def test_invalid_values_are_rejected_and_the_entered_data_is_kept(self):
        for field, value in (('activity_type', 'NO_EXISTE'), ('performed_on', 'no-es-fecha'), ('performed_on', '')):
            with self.subTest(field=field, value=value):
                response = self.client.post(reverse('activity_create'), self.payload(notes='Conservar', **{field: value}))

                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context['form'].errors)
                self.assertContains(response, 'Conservar')
        self.assertEqual(AgriculturalActivity.objects.count(), 2)

    def test_user_can_edit_an_own_activity(self):
        response = self.client.post(
            reverse('activity_edit', args=[self.activity.pk]),
            self.payload(activity_type=Type.IRRIGATION, performed_on='2025-03-11', notes='Corregida'),
        )

        self.assertRedirects(response, reverse('activity_list'))
        self.activity.refresh_from_db()
        self.assertEqual(
            (self.activity.activity_type, self.activity.performed_on, self.activity.notes),
            (Type.IRRIGATION, date(2025, 3, 11), 'Corregida'),
        )

    def test_editing_a_foreign_activity_returns_404(self):
        url = reverse('activity_edit', args=[self.foreign_activity.pk])

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.payload(crop_cycle=self.foreign_cycle.pk)).status_code, 404)
        self.foreign_activity.refresh_from_db()
        self.assertEqual(self.foreign_activity.notes, 'Deshierbe ajeno')

    def test_editing_cannot_move_an_activity_to_another_cycle(self):
        for cycle in (self.second_cycle, self.foreign_cycle):
            with self.subTest(cycle=cycle.pk):
                self.client.post(reverse('activity_edit', args=[self.activity.pk]), self.payload(crop_cycle=cycle.pk))
                self.activity.refresh_from_db()
                self.assertEqual(self.activity.crop_cycle, self.cycle)

    def test_user_without_cycles_is_asked_to_create_one_first(self):
        self.client.force_login(get_user_model().objects.create_user(username='newbie', password='test-password'))

        response = self.client.get(reverse('activity_create'))

        self.assertContains(response, 'Primero registra un ciclo de cultivo')
        self.assertContains(response, reverse('crop_cycle_create'))

    def test_activity_deletion_is_not_available(self):
        with self.assertRaises(NoReverseMatch):
            reverse('activity_delete', args=[self.activity.pk])
        self.assertEqual(self.client.post(f'/agriculture/activities/{self.activity.pk}/delete/').status_code, 404)
        self.assertTrue(AgriculturalActivity.objects.filter(pk=self.activity.pk).exists())

    def test_menu_entry_is_only_shown_to_authenticated_users(self):
        self.assertContains(self.client.get(reverse('activity_list')), f'href="{reverse("activity_list")}">Actividades<')

        self.client.logout()
        self.assertNotContains(self.client.get(reverse('dashboard_home')), f'href="{reverse("activity_list")}"')

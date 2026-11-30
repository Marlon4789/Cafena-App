from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from agriculture.forms import FarmForm
from agriculture.models import Farm


class FarmViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='farmer', password='test-password')
        self.other = User.objects.create_user(username='neighbor', password='test-password')
        self.farm = Farm.objects.create(owner=self.user, name='Mi finca')
        self.foreign = Farm.objects.create(owner=self.other, name='Finca ajena')
        self.client.force_login(self.user)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        for url in (reverse('farm_list'), reverse('farm_create'), reverse('farm_edit', args=[self.farm.pk])):
            with self.subTest(url=url):
                self.assertRedirects(
                    self.client.get(url), f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False,
                )

    def test_user_lists_only_own_farms(self):
        response = self.client.get(reverse('farm_list'))

        self.assertEqual(list(response.context['farms']), [self.farm])
        self.assertContains(response, 'Mi finca')
        self.assertNotContains(response, 'Finca ajena')

    def test_user_can_create_a_farm_and_becomes_its_owner(self):
        response = self.client.post(reverse('farm_create'), {
            'name': 'Finca nueva', 'municipality': 'Pitalito', 'total_area_ha': '3.5000', 'active': 'on',
        })

        self.assertRedirects(response, reverse('farm_list'))
        farm = Farm.objects.get(name='Finca nueva')
        self.assertEqual(farm.owner, self.user)
        self.assertEqual(farm.total_area_ha, Decimal('3.5000'))

    def test_form_has_no_owner_field_and_post_cannot_choose_the_owner(self):
        self.assertNotIn('owner', FarmForm().fields)

        self.client.post(reverse('farm_create'), {'name': 'Intento', 'owner': self.other.pk})
        self.assertEqual(Farm.objects.get(name='Intento').owner, self.user)

        self.client.post(reverse('farm_edit', args=[self.farm.pk]), {'name': 'Mi finca', 'owner': self.other.pk})
        self.farm.refresh_from_db()
        self.assertEqual(self.farm.owner, self.user)

    def test_user_can_edit_own_farm(self):
        response = self.client.post(reverse('farm_edit', args=[self.farm.pk]), {
            'name': 'Finca renombrada', 'code': 'F-1', 'active': 'on',
        })

        self.assertRedirects(response, reverse('farm_list'))
        self.farm.refresh_from_db()
        self.assertEqual((self.farm.name, self.farm.code), ('Finca renombrada', 'F-1'))

    def test_editing_a_foreign_farm_returns_404(self):
        url = reverse('farm_edit', args=[self.foreign.pk])

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'name': 'Robada'}).status_code, 404)
        self.foreign.refresh_from_db()
        self.assertEqual((self.foreign.name, self.foreign.owner), ('Finca ajena', self.other))

    def test_non_positive_area_is_rejected(self):
        for area in ('0', '-1'):
            with self.subTest(area=area):
                response = self.client.post(reverse('farm_create'), {'name': 'Mala área', 'total_area_ha': area})

                self.assertEqual(response.status_code, 200)
                self.assertIn('total_area_ha', response.context['form'].errors)
        self.assertFalse(Farm.objects.filter(name='Mala área').exists())

    def test_name_is_required(self):
        response = self.client.post(reverse('farm_create'), {'name': ''})

        self.assertIn('name', response.context['form'].errors)

    def test_farm_deletion_is_not_available(self):
        with self.assertRaises(NoReverseMatch):
            reverse('farm_delete', args=[self.farm.pk])
        self.assertEqual(self.client.post(f'/agriculture/farms/{self.farm.pk}/delete/').status_code, 404)
        self.assertTrue(Farm.objects.filter(pk=self.farm.pk).exists())

    def test_menu_entry_is_only_shown_to_authenticated_users(self):
        self.assertContains(self.client.get(reverse('farm_list')), f'href="{reverse("farm_list")}">Fincas<')

        self.client.logout()
        self.assertNotContains(self.client.get(reverse('dashboard_home')), f'href="{reverse("farm_list")}"')

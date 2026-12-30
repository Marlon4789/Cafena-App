from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model
from .models import Expense, ExpenseCategory


class ExpenseTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='expense-staff', password='test-password', is_staff=True)
        self.client.force_login(user)

    def test_expense_creation_and_list_view(self):
        category = ExpenseCategory.objects.create(name='Producción')
        Expense.objects.create(date=timezone.localdate(), category=category, description='Costo materia prima', amount=25000)

        response = self.client.get(reverse('expense_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Costo materia prima')

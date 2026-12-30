from django.urls import path
from . import views

urlpatterns = [
    path('', views.inventory_list, name='inventory_list'),
    path('purchases/new/', views.purchase_create, name='inventory_purchase_create'),
    path('adjustments/new/', views.adjustment_create, name='inventory_adjustment_create'),
]

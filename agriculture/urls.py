from django.urls import path

from agriculture import views

urlpatterns = [
    path('farms/', views.farm_list, name='farm_list'),
    path('farms/new/', views.farm_create, name='farm_create'),
    path('farms/<int:pk>/edit/', views.farm_edit, name='farm_edit'),
    path('lots/', views.lot_list, name='lot_list'),
    path('lots/new/', views.lot_create, name='lot_create'),
    path('lots/<int:pk>/edit/', views.lot_edit, name='lot_edit'),
    path('cycles/', views.crop_cycle_list, name='crop_cycle_list'),
    path('cycles/new/', views.crop_cycle_create, name='crop_cycle_create'),
    path('cycles/<int:pk>/edit/', views.crop_cycle_edit, name='crop_cycle_edit'),
    path('activities/', views.activity_list, name='activity_list'),
    path('activities/new/', views.activity_create, name='activity_create'),
    path('activities/<int:pk>/', views.activity_detail, name='activity_detail'),
    path('activities/<int:pk>/edit/', views.activity_edit, name='activity_edit'),
    path('activities/<int:pk>/inputs/new/', views.activity_input_create, name='activity_input_create'),
    path('activities/<int:pk>/labor/new/', views.activity_labor_create, name='activity_labor_create'),
    path('harvests/', views.harvest_list, name='harvest_list'),
    path('harvests/new/', views.harvest_create, name='harvest_create'),
    path('harvests/<int:pk>/register-inventory/', views.harvest_register_inventory, name='harvest_inventory_register'),
    path('production-batches/', views.production_batch_list, name='production_batch_list'),
    path('production-batches/new/', views.production_batch_create, name='production_batch_create'),
    path('production-batches/<int:pk>/', views.production_batch_detail, name='production_batch_detail'),
    path('production-batches/<int:pk>/quality/new/', views.quality_assessment_create, name='quality_assessment_create'),
]

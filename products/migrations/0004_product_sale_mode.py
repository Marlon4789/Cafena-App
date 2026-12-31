from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0003_product_production_cost_nullable'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='sale_mode',
            field=models.CharField(
                choices=[('PRESENTATION', 'Por presentación'), ('BULK', 'A granel')],
                default='PRESENTATION',
                max_length=20,
            ),
        ),
        migrations.RemoveConstraint(
            model_name='product',
            name='cafena_product_sellable_ready',
        ),
        migrations.AddConstraint(
            model_name='product',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(('is_sellable', False))
                    | (
                        models.Q(('sale_mode', 'BULK')) & models.Q(('base_unit', 'G'))
                        | (
                            models.Q(('sale_mode', 'PRESENTATION'))
                            & models.Q(('sale_price__isnull', False))
                            & models.Q(('sale_unit_quantity__gt', 0))
                            & models.Q(('base_unit__in', ('G', 'ML', 'UNIT')))
                        )
                    )
                ),
                name='cafena_product_sellable_ready',
            ),
        ),
    ]

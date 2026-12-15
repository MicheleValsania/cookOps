import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_organization_settings"),
        ("integration", "0013_cleaning_routine_roles"),
    ]

    operations = [
        migrations.CreateModel(
            name="CleaningProductHabit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("usage", models.CharField(max_length=160)),
                ("product", models.CharField(max_length=200)),
                ("site", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="core.site")),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("site", "usage"), name="uq_cleaning_product_habit_site_usage")],
            },
        ),
    ]

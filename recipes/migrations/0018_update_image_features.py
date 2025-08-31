from django.db import migrations, models

class Migration(migrations.Migration):

    dependencies = [
        ('recipes', '0017_recipe_image_colors_recipe_image_labels_and_more'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='recipe',
            name='image_colors',
        ),
        migrations.RemoveField(
            model_name='recipe',
            name='image_labels',
        ),
        migrations.RemoveField(
            model_name='recipe',
            name='image_objects',
        ),
        migrations.AddField(
            model_name='recipe',
            name='image_features',
            field=models.JSONField(blank=True, default=list, null=True),
        ),
        migrations.RemoveField(
            model_name='imagesearchquery',
            name='image_labels',
        ),
        migrations.RemoveField(
            model_name='imagesearchquery',
            name='image_objects',
        ),
        migrations.AddField(
            model_name='imagesearchquery',
            name='image_features',
            field=models.JSONField(default=list, null=True),
        ),
    ] 
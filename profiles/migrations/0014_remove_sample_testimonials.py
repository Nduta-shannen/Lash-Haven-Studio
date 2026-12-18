from django.db import migrations


def remove_sample_testimonials(apps, schema_editor):
    Testimonial = apps.get_model('profiles', 'Testimonial')
    Testimonial.objects.filter(is_sample=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('profiles', '0013_testimonial_is_sample'),
    ]

    operations = [
        migrations.RunPython(remove_sample_testimonials, migrations.RunPython.noop),
    ]

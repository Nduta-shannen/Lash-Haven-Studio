from django.db import migrations, models


SAMPLE_REVIEWS = (
    (
        'The consultation helped me choose a lash style that felt comfortable and natural.',
        1,
    ),
    (
        'I appreciated how the lash look was tailored to my eyes and the finish I wanted.',
        2,
    ),
    (
        'The appointment felt calm, and I left with a look that suited my everyday style.',
        3,
    ),
)


def add_sample_reviews(apps, schema_editor):
    Testimonial = apps.get_model('profiles', 'Testimonial')
    for quote, display_order in SAMPLE_REVIEWS:
        Testimonial.objects.get_or_create(
            client_name='Sample review',
            quote=quote,
            defaults={
                'display_order': display_order,
                'is_active': True,
                'is_sample': True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('profiles', '0012_appointment_studio_notes_offlinepayment'),
    ]

    operations = [
        migrations.AddField(
            model_name='testimonial',
            name='is_sample',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(add_sample_reviews, migrations.RunPython.noop),
    ]

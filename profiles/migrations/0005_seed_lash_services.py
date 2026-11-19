from decimal import Decimal

from django.db import migrations


SERVICE_DATA = [
    ('Classic Lashes', 'A soft, natural look with one extension applied to each suitable natural lash.', '2500.00', 90, 1),
    ('Cat Eye', 'A lifted outer-corner style mapped to complement your eye shape.', '3000.00', 105, 2),
    ('Volume Lashes', 'Lightweight handmade fans for a fuller, fluffy finish.', '4000.00', 120, 3),
    ('Wispy Lashes', 'A textured set with delicate spikes for an airy, defined finish.', '3500.00', 120, 4),
    ('Wet Set', 'A glossy, piecey finish with a softly defined lash-line effect.', '3500.00', 105, 5),
    ('Lash Removal', 'Gentle professional removal of extensions, with natural lash care in mind.', '800.00', 30, 6),
]


def add_services(apps, schema_editor):
    Service = apps.get_model('profiles', 'Service')
    for name, description, price, duration, order in SERVICE_DATA:
        Service.objects.get_or_create(
            name=name,
            defaults={
                'description': description,
                'price': Decimal(price),
                'price_is_sample': True,
                'duration_minutes': duration,
                'is_active': True,
                'display_order': order,
            },
        )


def remove_services(apps, schema_editor):
    Service = apps.get_model('profiles', 'Service')
    Service.objects.filter(name__in=[item[0] for item in SERVICE_DATA], price_is_sample=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('profiles', '0004_service_price_is_sample'),
    ]

    operations = [
        migrations.RunPython(add_services, remove_services),
    ]
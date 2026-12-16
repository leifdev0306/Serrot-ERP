from datetime import date

from django.db import migrations
from django.utils import timezone


ETA_CUTOFF = date(2026, 12, 14)


def archivar_contenedores_fuera_de_fecha(apps, schema_editor):
    Contenedor = apps.get_model('core', 'Contenedor')
    archived_at = timezone.now()
    Contenedor.objects.filter(
        archivado=False,
        eta_actual__lt=ETA_CUTOFF,
    ).update(
        archivado=True,
        fecha_archivado=archived_at,
        fecha_actualizacion=archived_at,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0007_remove_fichacostomipymedirecta_contenedor_and_more'),
    ]

    operations = [
        migrations.RunPython(
            archivar_contenedores_fuera_de_fecha,
            migrations.RunPython.noop,
        ),
    ]

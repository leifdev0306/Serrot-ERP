from decimal import Decimal

from django.db import migrations, models


def completar_datos_excel(apps, schema_editor):
    Contenedor = apps.get_model('core', 'Contenedor')
    FichaCosto = apps.get_model('core', 'FichaCosto')

    for contenedor in Contenedor.objects.only('id', 'datos_excel', 'pendiente_arribo').iterator():
        datos = contenedor.datos_excel or {}
        pendiente = datos.get('pendiente_arribo')
        if pendiente not in (None, ''):
            try:
                contenedor.pendiente_arribo = Decimal(str(pendiente))
                contenedor.save(update_fields=['pendiente_arribo'])
            except Exception:
                pass

        ficha = FichaCosto.objects.filter(contenedor_id=contenedor.pk).first()
        if ficha:
            usd = datos.get('factura_importadora_usd')
            eur = datos.get('factura_importadora_eur')
            changed = []
            try:
                if usd not in (None, ''):
                    ficha.factura_importadora_usd = Decimal(str(usd))
                    changed.append('factura_importadora_usd')
                if eur not in (None, ''):
                    ficha.factura_importadora_eur = Decimal(str(eur))
                    changed.append('factura_importadora_eur')
                if changed:
                    ficha.save(update_fields=changed)
            except Exception:
                pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_archive_containers_before_eta_cutoff'),
    ]

    operations = [
        migrations.AddField(
            model_name='contenedor',
            name='pendiente_arribo',
            field=models.DecimalField(
                decimal_places=2, default=Decimal('0'), max_digits=14,
                verbose_name='Pendiente de arribo',
                help_text='Importe que todavía falta pagar.',
            ),
        ),
        migrations.AlterField(
            model_name='contenedor',
            name='pago_liquidar',
            field=models.DecimalField(
                decimal_places=2, default=Decimal('0'), max_digits=14,
                verbose_name='Pago para liquidar saldo (ya pagado)',
                help_text='Importe que ya fue pagado para liquidar el saldo.',
            ),
        ),
        migrations.AddField(
            model_name='fichacosto',
            name='factura_importadora_usd',
            field=models.DecimalField(
                decimal_places=2, default=Decimal('0'), max_digits=14,
                verbose_name='Factura de la importadora (USD)',
                help_text='Base sobre la que se calcula el arancel aduanero.',
            ),
        ),
        migrations.AddField(
            model_name='fichacosto',
            name='factura_importadora_eur',
            field=models.DecimalField(
                decimal_places=2, default=Decimal('0'), max_digits=14,
                verbose_name='Factura de la importadora (EUR)',
            ),
        ),
        migrations.RunPython(completar_datos_excel, migrations.RunPython.noop),
    ]

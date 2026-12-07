"""Verifica invariantes de pagos, caja y crédito."""
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from core.models import Contenedor, Credito, MovimientoCaja, Pago


class Command(BaseCommand):
    help = 'Verifica invariantes del sistema'

    def handle(self, *args, **options):
        errors = []
        for contenedor in Contenedor.objects.filter(archivado=False):
            expected = contenedor.saldo_pendiente() <= 0
            if contenedor.pago_completo != expected:
                errors.append(
                    f'Pago completo inconsistente en {contenedor.numero_contenedor}.'
                )
        for pago in Pago.objects.filter(estado='PAGADO'):
            if pago.es_historico:
                continue
            has_movement = MovimientoCaja.objects.filter(pago=pago).exists()
            if pago.metodo == 'CREDITO' and has_movement:
                errors.append(f'El pago {pago.pk} de crédito tiene movimiento de caja.')
            elif pago.metodo != 'CREDITO' and not has_movement:
                errors.append(f'El pago {pago.pk} no tiene movimiento de caja.')
        for credito in Credito.objects.all():
            if credito.monto_usado + credito.monto_disponible() != credito.monto_otorgado:
                errors.append(f'El crédito {credito.pk} tiene saldo inconsistente.')
        principales = Credito.objects.filter(es_principal=True)
        principales_count = principales.count()
        if principales_count > 1:
            errors.append(
                f'INV-16: Hay {principales_count} líneas de crédito principales (debe haber 1).'
            )
        for credito in principales:
            if credito.monto_otorgado != Decimal('200000.00'):
                errors.append(
                    f'INV-16: Línea principal {credito.pk} tiene {credito.monto_otorgado} '
                    'en vez de 200000.'
                )
        if errors:
            for error in errors:
                self.stderr.write(self.style.ERROR(error))
            raise CommandError(f'Se encontraron {len(errors)} errores de consistencia.')
        self.stdout.write(self.style.SUCCESS('Todas las invariantes OK.'))

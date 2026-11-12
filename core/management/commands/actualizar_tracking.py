"""Solicita o actualiza el tracking de contenedores en tránsito."""
from django.core.management.base import BaseCommand

from core.models import Contenedor
from core.services.tracking import actualizar_contenedor


class Command(BaseCommand):
    help = 'Solicita o actualiza ETA/arribos mediante adapters de tracking'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument('--solo-naviera', action='store_true')

    def handle(self, *args, **options):
        qs = Contenedor.objects.filter(archivado=False, estado='TRANSITO').select_related(
            'naviera', 'orden', 'proveedor'
        )
        if options['solo_naviera']:
            qs = qs.filter(naviera__isnull=False)
        qs = qs.order_by('eta_actual', 'id')[:max(options['limit'], 0)]
        succeeded = arrivals = errors = 0
        for contenedor in qs:
            try:
                result = actualizar_contenedor(contenedor)
            except Exception as exc:
                self.stderr.write(f'{contenedor.numero_contenedor}: {exc}')
                errors += 1
                continue
            if result.get('ok'):
                succeeded += 1
                if result.get('arribo_aplicado'):
                    arrivals += 1
                    self.stdout.write(f'{contenedor.numero_contenedor} ARRIBÓ')
            else:
                errors += 1
                self.stderr.write(
                    f'{contenedor.numero_contenedor}: {result.get("reason", "error")}'
                )
        self.stdout.write(self.style.SUCCESS(
            f'Tracking: {succeeded} procesados, {arrivals} arribos registrados, '
            f'{errors} errores o solicitudes omitidas.'
        ))

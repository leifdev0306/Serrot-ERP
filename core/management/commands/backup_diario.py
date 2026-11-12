"""Copia de respaldo de la base de datos configurada."""
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Crea un backup de la base de datos'

    def add_arguments(self, parser):
        parser.add_argument('--dir', default=str(Path('backups').resolve()))

    def handle(self, *args, **options):
        output_dir = Path(options['dir'])
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        database = settings.DATABASES['default']
        if database['ENGINE'].endswith('sqlite3'):
            source = Path(database['NAME'])
            if not source.exists():
                raise CommandError(f'No existe la base SQLite: {source}')
            destination = output_dir / f'db_{timestamp}.sqlite3'
            shutil.copy2(source, destination)
        elif 'postgresql' in database['ENGINE']:
            destination = output_dir / f'db_{timestamp}.dump'
            environment = os.environ.copy()
            environment['PGPASSWORD'] = database['PASSWORD']
            command = [
                'pg_dump',
                '-h', database['HOST'],
                '-p', str(database['PORT']),
                '-U', database['USER'],
                '-Fc',
                '-f', str(destination),
                database['NAME'],
            ]
            subprocess.run(command, env=environment, check=True, capture_output=True, text=True)
        else:
            raise CommandError(f'Engine no soportado: {database["ENGINE"]}')
        self.stdout.write(self.style.SUCCESS(f'Backup creado: {destination}'))

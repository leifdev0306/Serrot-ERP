"""Form del wizard de pago con validación por modo y por contenedor."""
from decimal import Decimal, InvalidOperation

from django import forms
from django.conf import settings
from django.db.models import Sum

from core.models import Contenedor, Credito, Pago, SaldoAFavor, TasaCambio
from core.services.creditos import usd_a_eur


CENT = Decimal('0.01')
EPSILON = Decimal('0.02')
MAX_MONTO = Decimal('999999999999.99')


class PagoCatalogoForm(forms.Form):
    TIPOS_PAGO = [
        ('AUTO', 'Automático'),
        ('DEPOSITO', 'Depósito'),
        ('SALDO', 'Saldo'),
        ('TOTAL', 'Total'),
        ('GASTO_EXTRA', 'Gasto extra'),
    ]
    METODOS = [
        ('TRANSFERENCIA', 'Transferencia'),
        ('EFECTIVO', 'Efectivo'),
        ('CREDITO', 'Crédito'),
        ('CHEQUE', 'Cheque'),
        ('SALDO_FAVOR', 'Saldo a favor'),
    ]

    monto_presupuesto = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    tipo_pago = forms.ChoiceField(choices=TIPOS_PAGO, initial='AUTO')
    metodo_pago = forms.ChoiceField(choices=METODOS, initial='TRANSFERENCIA')
    credito_id = forms.IntegerField(required=False)
    fecha_pago = forms.DateField(required=False)
    numero_referencia = forms.CharField(max_length=100, required=False)
    notas = forms.CharField(required=False)
    archivo_comprobante = forms.FileField(required=False)
    asignaciones = forms.JSONField(required=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._asignaciones = []

    def clean_asignaciones(self):
        raw = self.cleaned_data['asignaciones']
        if not isinstance(raw, list) or not raw:
            raise forms.ValidationError('Debes seleccionar al menos un contenedor.')

        parsed = []
        seen = set()
        for item in raw:
            if not isinstance(item, dict):
                raise forms.ValidationError('Formato de asignación inválido.')
            try:
                tipo = item.get('tipo')
                raw_id = item.get('id')
                if isinstance(raw_id, bool):
                    raise ValueError
                container_id = int(str(raw_id))
                amount = Decimal(str(item.get('monto')))
                if not amount.is_finite() or amount <= 0:
                    raise ValueError
                rounded = amount.quantize(CENT)
            except (InvalidOperation, TypeError, ValueError):
                raise forms.ValidationError('Formato de asignación inválido.')

            if tipo != 'contenedor' or container_id <= 0:
                raise forms.ValidationError('La asignación debe ser un contenedor válido.')
            if amount != rounded or amount > MAX_MONTO:
                raise forms.ValidationError(
                    'Los montos deben tener hasta dos decimales y estar dentro del límite permitido.'
                )
            if container_id in seen:
                raise forms.ValidationError(f'Contenedor duplicado: #{container_id}.')
            seen.add(container_id)
            parsed.append({
                'tipo': 'contenedor',
                'id': container_id,
                'monto': rounded,
            })

        self._asignaciones = parsed
        return parsed

    def clean(self):
        data = super().clean()
        budget = data.get('monto_presupuesto')
        mode = data.get('tipo_pago')
        assignments = self._asignaciones
        if not budget or not mode or not assignments:
            return data

        total = sum((item['monto'] for item in assignments), Decimal('0'))
        if total > budget + EPSILON:
            raise forms.ValidationError(
                f'La suma asignada (${total}) excede el presupuesto (${budget}).'
            )

        container_ids = [item['id'] for item in assignments]
        containers = Contenedor.objects.filter(
            pk__in=container_ids,
            archivado=False,
            eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
        ).in_bulk()
        missing = [container_id for container_id in container_ids if container_id not in containers]
        if missing:
            raise forms.ValidationError(
                'Contenedor no encontrado o archivado: '
                + ', '.join(f'#{container_id}' for container_id in missing)
                + '.'
            )

        pending_totals = {}
        rows = Pago.objects.filter(
            contenedor_id__in=container_ids,
            estado='PENDIENTE',
            tipo__in=('DEPOSITO', 'SALDO'),
        ).values('contenedor_id', 'tipo').annotate(total=Sum('monto_usd'))
        for row in rows:
            pending_totals[(row['contenedor_id'], row['tipo'])] = Decimal(row['total'] or 0)

        for item in assignments:
            container = containers[item['id']]
            if mode == 'DEPOSITO':
                maximum = pending_totals.get((container.pk, 'DEPOSITO'), Decimal('0'))
            elif mode == 'SALDO':
                maximum = pending_totals.get((container.pk, 'SALDO'), Decimal('0'))
            elif mode in ('AUTO', 'TOTAL'):
                maximum = (
                    pending_totals.get((container.pk, 'DEPOSITO'), Decimal('0'))
                    + pending_totals.get((container.pk, 'SALDO'), Decimal('0'))
                )
            else:
                maximum = MAX_MONTO

            if maximum <= 0:
                label = 'depósito' if mode == 'DEPOSITO' else 'saldo'
                if mode in ('AUTO', 'TOTAL'):
                    label = 'depósito ni saldo'
                if mode != 'GASTO_EXTRA':
                    raise forms.ValidationError(
                        f'Contenedor {container.numero_contenedor}: no tiene {label} pendiente.'
                    )
            if item['monto'] > maximum:
                raise forms.ValidationError(
                    f'Contenedor {container.numero_contenedor}: monto '
                    f'${item["monto"]} excede el máximo permitido (${maximum}) en modo {mode}.'
                )

        if data.get('metodo_pago') == 'CREDITO':
            credit_id = data.get('credito_id')
            if not credit_id:
                raise forms.ValidationError('No se pudo identificar la línea de crédito principal.')
            try:
                credit = Credito.objects.get(
                    pk=credit_id,
                    es_principal=True,
                    activo=True,
                )
            except Credito.DoesNotExist:
                raise forms.ValidationError('La línea de crédito principal no está disponible.')
            tasa = TasaCambio.actual()
            if not tasa or tasa.eur_usd <= 0:
                raise forms.ValidationError(
                    'Registra una tasa EUR/USD válida antes de pagar con crédito.'
                )
            available = credit.monto_disponible()
            monto_credito = usd_a_eur(max(budget, total), tasa.eur_usd)
            if available < monto_credito:
                raise forms.ValidationError(
                    f'Crédito insuficiente. Disponible: €{available}, '
                    f'requerido: €{monto_credito} al cambio vigente.'
                )
        elif data.get('metodo_pago') == 'SALDO_FAVOR':
            available = SaldoAFavor.total_disponible()
            if available < total:
                raise forms.ValidationError(
                    f'Saldo a favor insuficiente. Disponible: ${available}, requerido: ${total}.'
                )

        data['_asignaciones_parsed'] = assignments
        data['_suma'] = total
        return data

    def get_asignaciones(self):
        return self._asignaciones

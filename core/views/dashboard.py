from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from core.models import Contenedor, Credito, CuentaEmpresa, CierreCaja, Pago
from core.services.notificaciones import resumen_notificaciones

@login_required
def dashboard(request):
    hoy = timezone.localdate()
    en_14 = hoy + timedelta(days=14)

    # KPIs
    pagos_urgentes = Pago.objects.filter(
        estado='PENDIENTE', fecha_vencimiento__lte=en_14, contenedor__archivado=False,
        contenedor__eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).count()

    arribos_proximos = Contenedor.objects.filter(
        archivado=False, estado='TRANSITO', eta_actual__gte=hoy, eta_actual__lte=en_14,
    ).order_by('eta_actual')[:10]

    primer_dia_mes = hoy.replace(day=1)
    pagado_mes = Pago.objects.filter(
        estado='PAGADO', fecha_pago__gte=primer_dia_mes,
    ).aggregate(t=Sum('monto_usd'))['t'] or Decimal('0')

    credito_disponible = Credito.obtener_linea_principal().monto_disponible()
    caja_total = sum((c.saldo_actual() for c in CuentaEmpresa.objects.filter(activa=True)), Decimal('0'))

    detenidos = Contenedor.objects.filter(archivado=False, estado='DETENIDO')[:10]
    urgentes = Pago.objects.filter(
        estado='PENDIENTE', fecha_vencimiento__lte=hoy + timedelta(days=3), contenedor__archivado=False,
        contenedor__eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).select_related('contenedor').order_by('fecha_vencimiento')[:10]

    cierre_hoy = CierreCaja.objects.filter(fecha=hoy).first()

    sin_swb = Contenedor.objects.filter(archivado=False, swb='', estado__in=['TRANSITO', 'ARRIBADO']).count()
    sin_manifiesto = Contenedor.objects.filter(archivado=False, estado='ARRIBADO', numero_manifiesto='').count()

    # Notificaciones
    notif = resumen_notificaciones(request.user)

    context = {
        'pagos_urgentes': pagos_urgentes,
        'arribos_proximos': arribos_proximos,
        'pagado_mes': pagado_mes,
        'credito_disponible': credito_disponible,
        'caja_total': caja_total,
        'caja_negativa': caja_total < 0,
        'detenidos': detenidos,
        'urgentes': urgentes,
        'cierre_hoy': cierre_hoy,
        'sin_swb': sin_swb,
        'sin_manifiesto': sin_manifiesto,
        'notificaciones': notif,
    }
    return render(request, 'dashboard/index.html', context)
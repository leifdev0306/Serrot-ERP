"""
Signals de Pago.

Puntos críticos:
- pre_save captura el estado y monto anteriores.
- pre_delete captura contenedores afectados (FK on_delete=SET_NULL).
- post_save sincroniza caja y recalcula pago_completo.
- post_delete recalcula pago_completo en contenedores capturados.
- Auditoría automática en cada save.
"""
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.utils import timezone

from core.models import Contenedor, Pago, PagoAuditoria


_ANTES = {}


@receiver(pre_save, sender=Pago)
def pago_pre_save(sender, instance: Pago, **kwargs):
    _ANTES[instance.pk] = {
        'estado': None,
        'monto_usd': None,
        'contenedor_id': instance.contenedor_id,
        'tipo': instance.tipo,
    }
    if instance.pk:
        try:
            prev = Pago.objects.only('estado', 'monto_usd', 'contenedor_id', 'tipo').get(pk=instance.pk)
            _ANTES[instance.pk] = {
                'estado': prev.estado,
                'monto_usd': str(prev.monto_usd),
                'contenedor_id': prev.contenedor_id,
                'tipo': prev.tipo,
            }
        except Pago.DoesNotExist:
            pass


@receiver(pre_delete, sender=Pago)
def pago_pre_delete(sender, instance: Pago, **kwargs):
    # Capturar contenedores afectados ANTES de que la FK quede en NULL
    instance._contenedores_afectados = list(
        Contenedor.objects.filter(pk=instance.contenedor_id).values_list('pk', flat=True)
    )
    # Eliminar movimiento de caja asociado (porque FK es SET_NULL)
    from core.services.caja import eliminar_movimiento_pago
    eliminar_movimiento_pago(instance.pk)


@receiver(post_save, sender=Pago)
def pago_post_save(sender, instance: Pago, created: bool, **kwargs):
    # 1) Sincronizar caja
    from core.services.caja import registrar_movimiento_pago
    try:
        registrar_movimiento_pago(instance)
    except Exception:
        pass  # nunca romper el save principal

    # 2) Recalcular pago_completo del contenedor
    _recalcular_pago_completo(instance.contenedor_id)

    # 3) Auditoría
    _auditar(instance, created)


@receiver(post_delete, sender=Pago)
def pago_post_delete(sender, instance: Pago, **kwargs):
    for cid in getattr(instance, '_contenedores_afectados', []):
        _recalcular_pago_completo(cid)


def _recalcular_pago_completo(contenedor_id):
    if not contenedor_id:
        return
    try:
        cont = Contenedor.objects.get(pk=contenedor_id)
    except Contenedor.DoesNotExist:
        return
    completo = cont.saldo_pendiente() <= 0
    if cont.pago_completo != completo:
        Contenedor.objects.filter(pk=contenedor_id).update(pago_completo=completo)


def _auditar(instance: Pago, created: bool):
    try:
        antes = _ANTES.pop(instance.pk, {})
        accion = 'CREADO' if created else 'MODIFICADO'
        PagoAuditoria.objects.create(
            pago_id=instance.pk,
            accion=accion,
            usuario=instance.creado_por or 'sistema',
            datos_anteriores=antes,
            datos_nuevos={
                'estado': instance.estado,
                'monto_usd': str(instance.monto_usd),
                'tipo': instance.tipo,
                'contenedor_id': instance.contenedor_id,
            },
        )
    except Exception:
        pass

"""Signals de Contenedor — historial de precios."""
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from core.models import Contenedor, PrecioHistorial


@receiver(pre_save, sender=Contenedor)
def contenedor_pre_save(sender, instance: Contenedor, **kwargs):
    instance._precio_anterior = None
    if instance.pk:
        try:
            prev = Contenedor.objects.only('precio_venta_usd').get(pk=instance.pk)
            instance._precio_anterior = prev.precio_venta_usd
        except Contenedor.DoesNotExist:
            pass


@receiver(post_save, sender=Contenedor)
def contenedor_post_save(sender, instance: Contenedor, created: bool, **kwargs):
    if created:
        return
    anterior = getattr(instance, '_precio_anterior', None)
    if anterior != instance.precio_venta_usd:
        try:
            PrecioHistorial.objects.create(
                contenedor=instance,
                precio_anterior=anterior,
                precio_nuevo=instance.precio_venta_usd,
            )
        except Exception:
            pass

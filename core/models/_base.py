"""Modelos abstractos base."""
from django.db import models


class TimeStampedModel(models.Model):
    """Añade fecha_creacion y fecha_actualizacion."""
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    fecha_actualizacion = models.DateTimeField(auto_now=True, verbose_name='Última actualización')

    class Meta:
        abstract = True


class SoftDeleteModel(TimeStampedModel):
    """Soft delete vía archivado. Solo usar donde no se pueda borrar por FKs."""
    archivado = models.BooleanField(default=False, db_index=True)
    fecha_archivado = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

"""Tasa de cambio EUR/USD consultable por fecha."""
from django.db import models
from ._base import TimeStampedModel


class TasaCambio(TimeStampedModel):
    fecha = models.DateField(unique=True, db_index=True)
    eur_usd = models.DecimalField(
        max_digits=10, decimal_places=4,
        help_text='1 EUR = X USD',
    )
    usd_cup = models.DecimalField(
        max_digits=12, decimal_places=4, null=True, blank=True,
        help_text='1 USD = X CUP (opcional, informativo).',
    )

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Tasa de cambio'
        verbose_name_plural = 'Tasas de cambio'

    def __str__(self):
        return f'{self.fecha}: EUR/USD={self.eur_usd}'

    @classmethod
    def actual(cls):
        return cls.objects.order_by('-fecha').first()

"""Al crear User, crear PerfilUsuario."""
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

from core.models import PerfilUsuario


@receiver(post_save, sender=User)
def crear_perfil(sender, instance: User, created: bool, **kwargs):
    if created:
        PerfilUsuario.objects.get_or_create(usuario=instance)

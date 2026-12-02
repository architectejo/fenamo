"""Invalide la copie en cache des réglages dès qu'ils changent : effet immédiat, sans redémarrage."""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from services import reglages as service

from .models import Config


@receiver([post_save, post_delete], sender=Config)
def _invalider(sender, **kwargs):
    service.invalider()

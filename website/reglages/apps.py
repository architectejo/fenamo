from django.apps import AppConfig


class ReglagesConfig(AppConfig):
    name = "reglages"
    default_auto_field = "django.db.models.BigAutoField"
    verbose_name = "Réglages du site"

    def ready(self):
        from . import signaux  # noqa: F401  (invalide le cache à l'enregistrement)

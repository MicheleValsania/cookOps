from django.apps import AppConfig


class TracciaConfig(AppConfig):
    """Kitchen app backend (formerly the separate Traccia service): lots, labels, temperatures, HACCP tasks,
    controls and non-conformities. Identity, organizations and sites come from apps.core."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.traccia"
    label = "traccia"

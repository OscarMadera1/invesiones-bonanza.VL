import secrets
from django.contrib.auth.models import User
from django.db import models


class ApiToken(models.Model):
    """Token de autenticación para sesiones de la app móvil."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_tokens')
    key = models.CharField(max_length=64, unique=True, db_index=True)
    device_name = models.CharField(max_length=120, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    activo = models.BooleanField(default=True)

    @classmethod
    def crear_para_usuario(cls, user, device_name=''):
        return cls.objects.create(
            user=user,
            key=secrets.token_hex(32),
            device_name=device_name[:120],
        )

    def __str__(self):
        return f"Token {self.user.username} ({self.key[:8]}...)"


class SyncLog(models.Model):
    """Registro de idempotencia para evitar duplicados al sincronizar desde SQLite móvil."""
    ENTIDAD_CHOICES = [
        ('pago', 'Pago'),
        ('visita', 'Visita de Cobro'),
        ('venta', 'Venta'),
        ('cliente', 'Cliente'),
    ]

    client_uuid = models.CharField(max_length=64, unique=True, db_index=True)
    entidad = models.CharField(max_length=20, choices=ENTIDAD_CHOICES)
    server_id = models.PositiveIntegerField()
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.entidad} #{self.server_id} ({self.client_uuid})"

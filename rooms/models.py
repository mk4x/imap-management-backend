import secrets

from django.db import models


def generate_qr_token() -> str:
    return secrets.token_urlsafe(16)


class Room(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100, blank=True)
    building = models.CharField(max_length=100)
    floor = models.IntegerField()
    qr_token = models.CharField(
        max_length=32,
        unique=True,
        default=generate_qr_token,
        editable=False,
    )

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code

    def save(self, *args, **kwargs) -> None:
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

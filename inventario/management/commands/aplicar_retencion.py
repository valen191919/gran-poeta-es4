"""
python manage.py aplicar_retencion

ES3-C3: aplica la política de conservación de la bitácora de auditoría.
  * Tras RETENCION_IP_DIAS (90) se elimina la IP de los registros.
  * Tras RETENCION_AUDITORIA_DIAS (365) se purga el registro completo.
Pensado para ejecutarse de forma programada (por ejemplo, una vez al día).
"""
from django.conf import settings
from django.core.management.base import BaseCommand

from inventario.auditoria import registrar_evento
from inventario.models import RegistroAuditoria


class Command(BaseCommand):
    help = "Aplica la política de retención de la bitácora de auditoría."

    def handle(self, *args, **options):
        resultado = RegistroAuditoria.aplicar_retencion(
            dias_ip=settings.RETENCION_IP_DIAS, dias_registro=settings.RETENCION_AUDITORIA_DIAS)
        registrar_evento("RETENCION_AUDITORIA", usuario_texto="sistema", **resultado)
        self.stdout.write(self.style.SUCCESS(
            f"IPs eliminadas: {resultado['ips_eliminadas']} | registros purgados: {resultado['registros_purgados']}"))

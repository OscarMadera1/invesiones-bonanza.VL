from datetime import timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobros.models import Cuota
from empleados.models import Empleado
from inventario.models import Bodega, Municipio
from zonas.models import Zona
from .models import Cliente


class ClientesFase2Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cli_user', password='secretpassword123')
        self.municipio = Municipio.objects.create(nombre='Lorica')
        self.bodega = Bodega.objects.create(nombre='Bodega Lorica', municipio=self.municipio)
        self.cobrador = Empleado.objects.create(
            identificacion='7001',
            nombre='Pedro',
            apellido='Sánchez',
            tipo='cobrador',
        )
        self.zona = Zona.objects.create(
            nombre='Sur',
            municipio='Lorica',
            cobrador_asignado=self.cobrador,
            bodega=self.bodega,
        )
        self.cliente = Cliente.objects.create(
            identificacion='6001',
            nombre='Elena',
            apellido='Castro',
            codeudor='Rosa',
            telefono='3123456789',
            direccion='Calle 9',
            zona=self.zona,
            municipio=self.municipio,
        )

    def test_estado_cuenta_cliente_requiere_login(self):
        url = reverse('bonanza_clientes:cliente_detail', args=[self.cliente.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])

    def test_estado_cuenta_cliente_muestra_mora_y_saldo(self):
        self.client.force_login(self.user)
        Cuota.objects.create(
            cliente=self.cliente,
            monto=Decimal('40000.00'),
            fecha_vencimiento=timezone.localdate() - timedelta(days=3),
            pagado=False,
        )
        url = reverse('bonanza_clientes:cliente_detail', args=[self.cliente.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Elena Castro')
        self.assertContains(resp, 'En mora')
        self.assertContains(resp, '40000')
        self.assertEqual(resp.context['saldo_pendiente'], Decimal('40000.00'))
        self.assertEqual(resp.context['cuotas_vencidas_count'], 1)

    def test_mapa_clientes_renderiza_clientes_con_gps_y_sin_gps(self):
        self.client.force_login(self.user)
        self.cliente.latitud = Decimal('8.7479840')
        self.cliente.longitud = Decimal('-75.8814280')
        self.cliente.save()

        resp = self.client.get(reverse('bonanza_clientes:cliente_mapa'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['clientes_con_gps'], 1)
        self.assertContains(resp, 'Elena Castro')

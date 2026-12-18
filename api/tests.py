import base64
import json
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from cobros.models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro
from empleados.models import Empleado
from inventario.models import Bodega, Categoria, InventarioBodega, MovimientoInventario, Municipio, Producto
from proveedores.models import Proveedor
from ventas.models import Venta
from zonas.models import Zona


class MobileSyncApiTests(TestCase):
    def setUp(self):
        self.user_cobrador = User.objects.create_user(username='mob_cobr', password='password123')
        self.user_vendedor = User.objects.create_user(username='mob_vend', password='password123')

        self.municipio = Municipio.objects.create(nombre='Tierralta')
        self.bodega = Bodega.objects.create(nombre='Bodega Tierralta', municipio=self.municipio)
        self.cobrador = Empleado.objects.create(
            usuario=self.user_cobrador,
            identificacion='MC01',
            nombre='Jorge',
            apellido='Rojas',
            tipo='cobrador',
            activo=True,
        )
        self.vendedor = Empleado.objects.create(
            usuario=self.user_vendedor,
            identificacion='MV01',
            nombre='Camilo',
            apellido='Sánchez',
            tipo='vendedor',
            activo=True,
        )
        self.zona = Zona.objects.create(
            nombre='Tierralta Rural',
            municipio='Tierralta',
            cobrador_asignado=self.cobrador,
            bodega=self.bodega,
        )
        self.cliente = Cliente.objects.create(
            identificacion='MCL01',
            nombre='Sharol',
            apellido='Martínez',
            codeudor='Luis',
            telefono='3005551234',
            direccion='Vereda Puertas Negras',
            zona=self.zona,
            municipio=self.municipio,
            latitud=Decimal('8.1720000'),
            longitud=Decimal('-76.0590000'),
        )
        self.categoria = Categoria.objects.create(nombre='Hogar')
        self.proveedor = Proveedor.objects.create(
            codigo='PM01', nombre='Prov Móvil', direccion='Calle 1', telefono='3100001111'
        )
        self.producto = Producto.objects.create(
            nombre='Ventilador',
            categoria=self.categoria,
            descripcion='Ventilador 18 pulgadas',
            precio=Decimal('150000.00'),
            precio_venta=Decimal('250000.00'),
            proveedor=self.proveedor,
        )
        self.inventario = InventarioBodega.objects.create(
            bodega=self.bodega, producto=self.producto, cantidad=8, cantidad_minima=2
        )
        self.ruta = RutaCobro.objects.create(
            nombre='Puertas Negras',
            municipio=self.municipio,
            zona=self.zona,
            cobrador=self.cobrador,
            fecha_programada=timezone.localdate(),
        )
        self.cuota = Cuota.objects.create(
            cliente=self.cliente,
            monto=Decimal('50000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )

    def _login(self, username, password='password123'):
        resp = self.client.post(
            reverse('api:api_login'),
            data=json.dumps({'username': username, 'password': password, 'device_name': 'Android Test'}),
            content_type='application/json',
        )
        return resp

    def test_auth_login_me_y_logout(self):
        # Credenciales inválidas -> 401
        bad = self._login('mob_cobr', 'wrongpass')
        self.assertEqual(bad.status_code, 401)

        # Login exitoso -> token + rol cobrador
        ok = self._login('mob_cobr')
        self.assertEqual(ok.status_code, 200)
        data = ok.json()
        token = data['token']
        self.assertEqual(data['user']['role'], 'cobrador')

        # /me con token válido -> 200
        me = self.client.get(reverse('api:api_me'), HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()['user']['username'], 'mob_cobr')

        # Logout revoca token
        out = self.client.post(reverse('api:api_logout'), HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(out.status_code, 200)
        me_after = self.client.get(reverse('api:api_me'), HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(me_after.status_code, 401)

    def test_sync_pull_cobrador_y_vendedor(self):
        token_c = self._login('mob_cobr').json()['token']
        pull_c = self.client.get(reverse('api:sync_pull'), HTTP_AUTHORIZATION=f'Bearer {token_c}')
        self.assertEqual(pull_c.status_code, 200)
        dc = pull_c.json()
        self.assertEqual(len(dc['rutas']), 1)
        self.assertEqual(len(dc['cuotas']), 1)
        self.assertEqual(len(dc['clientes']), 1)
        self.assertEqual(dc['clientes'][0]['lat'], 8.172)

        token_v = self._login('mob_vend').json()['token']
        pull_v = self.client.get(reverse('api:sync_pull'), HTTP_AUTHORIZATION=f'Bearer {token_v}')
        self.assertEqual(pull_v.status_code, 200)
        dv = pull_v.json()
        self.assertEqual(len(dv['productos']), 1)
        self.assertEqual(len(dv['inventario']), 1)
        self.assertEqual(dv['inventario'][0]['cantidad'], 8)

    def test_sync_push_cobrador_idempotente_con_evidencia_y_cierre(self):
        token_c = self._login('mob_cobr').json()['token']
        img_b64 = base64.b64encode(b'\x89PNG\r\n\x1a\nfakeimg').decode('ascii')
        promesa_fecha = (timezone.localdate() + timedelta(days=2)).isoformat()

        batch = {
            'pagos': [
                {
                    'client_uuid': 'pago-uuid-001',
                    'cuota_id': self.cuota.id,
                    'monto_pagado': '50000.00',
                    'metodo_pago': 'nequi',
                    'comprobante': 'NEQ-555',
                    'latitud': 8.1721,
                    'longitud': -76.0591,
                    'evidencia_base64': img_b64,
                    'evidencia_nombre': 'comprobante.png',
                }
            ],
            'visitas': [
                {
                    'client_uuid': 'visita-uuid-001',
                    'ruta_id': self.ruta.id,
                    'cliente_id': self.cliente.id,
                    'cuota_id': self.cuota.id,
                    'resultado': 'promesa_pago',
                    'fecha_promesa': promesa_fecha,
                    'observaciones': 'Promesa offline',
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp1 = self.client.post(
                    reverse('api:sync_push'),
                    data=json.dumps(batch),
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {token_c}',
                )
                self.assertEqual(resp1.status_code, 200)
                r1 = resp1.json()
                self.assertEqual(r1['resumen']['synced'], 2)
                self.assertEqual(r1['resumen']['errors'], 0)

                self.cuota.refresh_from_db()
                self.assertTrue(self.cuota.pagado)
                self.assertEqual(Pago.objects.count(), 1)
                self.assertEqual(VisitaCobro.objects.count(), 1)

                # Reenviar el mismo lote -> idempotente (duplicate, no duplica registros)
                resp2 = self.client.post(
                    reverse('api:sync_push'),
                    data=json.dumps(batch),
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {token_c}',
                )
                self.assertEqual(resp2.status_code, 200)
                r2 = resp2.json()
                self.assertEqual(r2['resumen']['duplicates'], 2)
                self.assertEqual(Pago.objects.count(), 1)
                self.assertEqual(VisitaCobro.objects.count(), 1)

        # Cierre de caja desde móvil
        cierre_resp = self.client.post(
            reverse('api:api_cierre_crear'),
            data=json.dumps({'gastos_ruta': '5000', 'efectivo_entregado': '0'}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token_c}',
        )
        self.assertEqual(cierre_resp.status_code, 201)
        self.assertEqual(cierre_resp.json()['cierre']['total_digital'], 50000.0)
        self.assertEqual(CierreCaja.objects.count(), 1)

    def test_sync_push_venta_credito_offline_e_idempotencia(self):
        token_v = self._login('mob_vend').json()['token']
        batch = {
            'ventas': [
                {
                    'client_uuid': 'venta-uuid-001',
                    'cliente_id': self.cliente.id,
                    'municipio_id': self.municipio.id,
                    'zona_id': self.zona.id,
                    'descuento': '10',
                    'tipo_venta': 'credito',
                    'cuota_inicial': '25000',
                    'numero_cuotas': 4,
                    'periodicidad': 'semanal',
                    'detalles': [{'producto_id': self.producto.id, 'cantidad': 2}],
                }
            ]
        }
        # 2 * 250,000 = 500,000; -10% = 450,000; -25,000 inicial = 425,000 en 4 cuotas
        resp = self.client.post(
            reverse('api:sync_push'),
            data=json.dumps(batch),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token_v}',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['resumen']['synced'], 1)
        venta = Venta.objects.latest('id')
        self.assertEqual(venta.total, Decimal('450000.00'))
        self.assertEqual(venta.cuotas.count(), 4)
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 6)
        self.assertTrue(MovimientoInventario.objects.filter(venta=venta, tipo='salida_venta', cantidad=2).exists())

        # Reenvío del mismo UUID NO vuelve a descontar stock
        resp_dup = self.client.post(
            reverse('api:sync_push'),
            data=json.dumps(batch),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token_v}',
        )
        self.assertEqual(resp_dup.json()['resumen']['duplicates'], 1)
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 6)

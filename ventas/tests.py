from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from cobros.models import Cuota, Pago
from empleados.models import Empleado
from inventario.models import Bodega, Categoria, InventarioBodega, MovimientoInventario, Municipio, Producto
from proveedores.models import Proveedor
from zonas.models import Zona
from .models import Venta, VentaDetalle


class VentasFase1Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='admin_test', password='secretpassword123')
        self.municipio = Municipio.objects.create(nombre='Montería')
        self.bodega = Bodega.objects.create(nombre='Bodega Central', municipio=self.municipio)
        self.vendedor = Empleado.objects.create(
            identificacion='1001',
            nombre='Carlos',
            apellido='Pérez',
            tipo='vendedor',
        )
        self.cobrador = Empleado.objects.create(
            identificacion='1002',
            nombre='Ana',
            apellido='Gómez',
            tipo='cobrador',
        )
        self.zona = Zona.objects.create(
            nombre='Zona Norte',
            municipio='Montería',
            cobrador_asignado=self.cobrador,
            bodega=self.bodega,
        )
        self.cliente = Cliente.objects.create(
            identificacion='2001',
            nombre='Luis',
            apellido='Martínez',
            codeudor='Pedro',
            telefono='3001234567',
            direccion='Calle 1 # 2-3',
            zona=self.zona,
            municipio=self.municipio,
        )
        self.categoria = Categoria.objects.create(nombre='Electrodomésticos')
        self.proveedor = Proveedor.objects.create(
            codigo='00123',
            nombre='Proveedor Uno',
            direccion='Av Principal',
            telefono='3109876543',
        )
        self.producto = Producto.objects.create(
            nombre='Licuadora',
            categoria=self.categoria,
            descripcion='Licuadora 600W',
            precio=Decimal('80000.00'),
            precio_venta=Decimal('120000.00'),
            proveedor=self.proveedor,
        )
        self.inventario = InventarioBodega.objects.create(
            bodega=self.bodega,
            producto=self.producto,
            cantidad=10,
            cantidad_minima=2,
        )

    def _crear_venta_ejemplo(self, cantidad=2):
        venta = Venta.objects.create(
            cliente=self.cliente,
            vendedor=self.vendedor,
            descuento=Decimal('0.00'),
            latitud=Decimal('8.7479840'),
            longitud=Decimal('-75.8814280'),
            municipio=self.municipio,
            zona=self.zona,
            total=self.producto.precio_venta * cantidad,
            estado='pendiente',
        )
        VentaDetalle.objects.create(
            venta=venta,
            producto=self.producto,
            cantidad=cantidad,
            precio_unitario=self.producto.precio_venta,
            subtotal=self.producto.precio_venta * cantidad,
        )
        self.inventario.cantidad -= cantidad
        self.inventario.save()
        return venta

    def test_vistas_ventas_requieren_login(self):
        venta = self._crear_venta_ejemplo()
        urls = [
            reverse('home'),
            reverse('ventas:venta_list'),
            reverse('ventas:venta_crear'),
            reverse('ventas:venta_detalle', args=[venta.pk]),
            reverse('ventas:venta_editar', args=[venta.pk]),
            reverse('ventas:venta_eliminar', args=[venta.pk]),
            reverse('ventas:mapa_ventas'),
            reverse('ventas:stock_disponible'),
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f'{url} debería redirigir sin login')
            self.assertIn('/account/login/', resp['Location'])

    def test_crear_venta_calcula_precio_en_servidor_y_descuenta_stock(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '10',
                'latitud': '',
                'longitud': '',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'contado',
                'producto[]': [str(self.producto.id)],
                'cantidad[]': ['3'],
                'precio[]': ['1.00'],
                'subtotal[]': ['3.00'],
            },
        )
        self.assertRedirects(resp, reverse('ventas:venta_list'))
        venta = Venta.objects.latest('id')
        self.assertEqual(venta.total, Decimal('324000.00'))
        self.assertEqual(venta.estado, 'finalizada')
        self.assertEqual(venta.cuotas.count(), 0)
        self.assertEqual(venta.saldo_pendiente, Decimal('0.00'))
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 7)
        self.assertTrue(
            MovimientoInventario.objects.filter(
                venta=venta, tipo='salida_venta', cantidad=3, stock_anterior=10, stock_nuevo=7
            ).exists()
        )

    def test_crear_venta_consolida_productos_repetidos_contra_stock(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'producto[]': [str(self.producto.id), str(self.producto.id)],
                'cantidad[]': ['6', '6'],
                'precio[]': ['120000', '120000'],
                'subtotal[]': ['720000', '720000'],
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Venta.objects.count(), 0)
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 10)

    def test_editar_venta_muestra_precio_unitario_y_ajusta_stock(self):
        self.client.force_login(self.user)
        venta = self._crear_venta_ejemplo(cantidad=3)

        get_resp = self.client.get(reverse('ventas:venta_editar', args=[venta.pk]))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'name="precio" class="form-control precio" value="120000.00"')

        post_resp = self.client.post(
            reverse('ventas:venta_editar', args=[venta.pk]),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'latitud': '8.7479840',
                'longitud': '-75.8814280',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'contado',
                'producto': [str(self.producto.id)],
                'cantidad': ['5'],
            },
        )
        self.assertRedirects(post_resp, reverse('ventas:venta_list'))
        venta.refresh_from_db()
        self.assertEqual(venta.total, Decimal('600000.00'))
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 5)

        fail_resp = self.client.post(
            reverse('ventas:venta_editar', args=[venta.pk]),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'contado',
                'producto': [str(self.producto.id)],
                'cantidad': ['15'],
            },
        )
        self.assertEqual(fail_resp.status_code, 200)
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 5)

    def test_eliminar_venta_restaura_stock_sin_protected_error(self):
        self.client.force_login(self.user)
        venta = self._crear_venta_ejemplo(cantidad=4)
        resp = self.client.post(reverse('ventas:venta_eliminar', args=[venta.pk]))
        self.assertRedirects(resp, reverse('ventas:venta_list'))
        self.assertFalse(Venta.objects.filter(pk=venta.pk).exists())
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 10)
        self.assertTrue(
            MovimientoInventario.objects.filter(
                tipo='devolucion_venta', cantidad=4, stock_anterior=6, stock_nuevo=10
            ).exists()
        )

    def test_detalle_y_mapa_ventas_renderizan_ok(self):
        self.client.force_login(self.user)
        venta = self._crear_venta_ejemplo(cantidad=1)
        self.assertEqual(self.client.get(reverse('ventas:venta_detalle', args=[venta.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('ventas:mapa_ventas')).status_code, 200)
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)

    # --- Tests Fase 2: Crédito, plan de cuotas, pagos y protección ---
    def test_venta_credito_genera_cuotas_exactas_con_redondeo(self):
        self.client.force_login(self.user)
        # 1 unidad = $120,000; cuota inicial = $20,000 => financiar $100,000 en 3 cuotas mensuales
        fecha_inicio = date(2027, 1, 31)
        resp = self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'credito',
                'cuota_inicial': '20000.00',
                'numero_cuotas': '3',
                'periodicidad': 'mensual',
                'fecha_primer_pago': fecha_inicio.isoformat(),
                'producto[]': [str(self.producto.id)],
                'cantidad[]': ['1'],
            },
        )
        self.assertRedirects(resp, reverse('ventas:venta_list'))
        venta = Venta.objects.latest('id')
        self.assertEqual(venta.tipo_venta, 'credito')
        self.assertEqual(venta.estado, 'pendiente')
        self.assertEqual(venta.saldo_pendiente, Decimal('100000.00'))

        cuotas = list(venta.cuotas.order_by('numero_cuota'))
        self.assertEqual(len(cuotas), 3)
        # 33333.33 + 33333.33 + 33333.34 = 100000.00 exactos
        self.assertEqual(cuotas[0].monto, Decimal('33333.33'))
        self.assertEqual(cuotas[1].monto, Decimal('33333.33'))
        self.assertEqual(cuotas[2].monto, Decimal('33333.34'))
        self.assertEqual(sum(c.monto for c in cuotas), Decimal('100000.00'))
        # Fin de mes seguro: 31 ene -> 28 feb -> 31 mar
        self.assertEqual(cuotas[0].fecha_vencimiento, date(2027, 1, 31))
        self.assertEqual(cuotas[1].fecha_vencimiento, date(2027, 2, 28))
        self.assertEqual(cuotas[2].fecha_vencimiento, date(2027, 3, 31))

    def test_venta_credito_rechaza_cuota_inicial_mayor_al_total(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'credito',
                'cuota_inicial': '150000.00',
                'numero_cuotas': '2',
                'periodicidad': 'semanal',
                'producto[]': [str(self.producto.id)],
                'cantidad[]': ['1'],
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Venta.objects.count(), 0)
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 10)

    def test_ciclo_completo_abonos_saldan_cuota_y_venta_y_bloquean_edicion(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'credito',
                'cuota_inicial': '20000.00',
                'numero_cuotas': '2',
                'periodicidad': 'semanal',
                'producto[]': [str(self.producto.id)],
                'cantidad[]': ['1'],
            },
        )
        venta = Venta.objects.latest('id')
        c1, c2 = list(venta.cuotas.order_by('numero_cuota'))
        self.assertEqual(c1.monto, Decimal('50000.00'))

        # Abono parcial de $30,000 a cuota 1
        Pago.objects.create(
            cuota=c1,
            cobrador=self.cobrador,
            monto_pagado=Decimal('30000.00'),
            metodo_pago='efectivo',
        )
        c1.refresh_from_db()
        venta.refresh_from_db()
        self.assertFalse(c1.pagado)
        self.assertEqual(c1.saldo_pendiente, Decimal('20000.00'))
        self.assertEqual(venta.estado, 'pendiente')
        self.assertEqual(venta.saldo_pendiente, Decimal('70000.00'))

        # No se puede editar ni eliminar la venta porque ya tiene pagos
        edit_resp = self.client.post(reverse('ventas:venta_editar', args=[venta.pk]), {})
        self.assertRedirects(edit_resp, reverse('ventas:venta_detalle', args=[venta.pk]))
        del_resp = self.client.post(reverse('ventas:venta_eliminar', args=[venta.pk]))
        self.assertRedirects(del_resp, reverse('ventas:venta_list'))
        self.assertTrue(Venta.objects.filter(pk=venta.pk).exists())

        # Completar cuota 1 ($20,000) y pagar cuota 2 ($50,000)
        Pago.objects.create(cuota=c1, cobrador=self.cobrador, monto_pagado=Decimal('20000.00'), metodo_pago='nequi')
        pago_final = Pago.objects.create(
            cuota=c2, cobrador=self.cobrador, monto_pagado=Decimal('50000.00'), metodo_pago='transferencia'
        )

        c1.refresh_from_db()
        c2.refresh_from_db()
        venta.refresh_from_db()
        self.assertTrue(c1.pagado)
        self.assertTrue(c2.pagado)
        self.assertEqual(venta.estado, 'finalizada')
        self.assertEqual(venta.saldo_pendiente, Decimal('0.00'))

        # Eliminar último pago revierte cuota 2 a pendiente y venta a pendiente
        pago_final.delete()
        c2.refresh_from_db()
        venta.refresh_from_db()
        self.assertFalse(c2.pagado)
        self.assertEqual(venta.estado, 'pendiente')
        self.assertEqual(venta.saldo_pendiente, Decimal('50000.00'))

    # --- Tests Paso 3: Rentabilidad, Comisiones, Cartera por Edades, Exportación CSV, Alerta Mora y PWA ---
    def test_utilidad_venta_y_alerta_cliente_mora_api(self):
        self.client.force_login(self.user)
        # Costo = 80,000, Venta = 120,000 => Utilidad = 40,000 por unidad (x2 = 80,000)
        venta = self._crear_venta_ejemplo(cantidad=2)
        self.assertEqual(venta.costo_total_productos, Decimal('160000.00'))
        self.assertEqual(venta.utilidad_estimada, Decimal('80000.00'))

        # Sin cuotas vencidas: en_mora = False
        resp_ok = self.client.get(reverse('ventas:cliente_estado_cartera'), {'cliente_id': self.cliente.id})
        self.assertEqual(resp_ok.status_code, 200)
        self.assertFalse(resp_ok.json()['en_mora'])

        # Con cuota vencida: en_mora = True
        Cuota.objects.create(
            venta=venta,
            cliente=self.cliente,
            numero_cuota=1,
            monto=Decimal('50000.00'),
            fecha_vencimiento=timezone.localdate() - timedelta(days=20),
            pagado=False,
        )
        resp_mora = self.client.get(reverse('ventas:cliente_estado_cartera'), {'cliente_id': self.cliente.id})
        data = resp_mora.json()
        self.assertTrue(data['en_mora'])
        self.assertEqual(data['cuotas_vencidas'], 1)
        self.assertEqual(data['saldo_vencido'], 50000.0)

    def test_panel_reportes_exportaciones_csv_y_pwa(self):
        self.client.force_login(self.user)
        self.vendedor.porcentaje_comision = Decimal('10.00')
        self.vendedor.save()
        self.cobrador.porcentaje_comision = Decimal('5.00')
        self.cobrador.save()

        venta = self._crear_venta_ejemplo(cantidad=1)  # Total 120,000, Costo 80,000, Utilidad 40,000
        cuota = Cuota.objects.create(
            venta=venta,
            cliente=self.cliente,
            numero_cuota=1,
            monto=Decimal('60000.00'),
            fecha_vencimiento=timezone.localdate() - timedelta(days=10),
            pagado=False,
        )
        Pago.objects.create(
            cuota=cuota,
            cobrador=self.cobrador,
            monto_pagado=Decimal('20000.00'),
            metodo_pago='efectivo',
        )

        # Panel reportes
        resp = self.client.get(reverse('reportes_panel'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total_vendido'], Decimal('120000.00'))
        self.assertEqual(resp.context['utilidad_bruta'], Decimal('40000.00'))
        # Comisión vendedor: 10% de 120,000 = 12,000; cobrador: 5% de 20,000 = 1,000 => 13,000
        self.assertEqual(resp.context['total_comisiones'], Decimal('13000.00'))

        # 4 Exportaciones CSV compatibles con Excel (UTF-8 BOM + ;)
        for url_name in ('exportar_ventas_csv', 'exportar_cartera_csv', 'exportar_comisiones_csv', 'exportar_inventario_csv'):
            csv_resp = self.client.get(reverse(url_name))
            self.assertEqual(csv_resp.status_code, 200)
            self.assertIn('text/csv', csv_resp['Content-Type'])
            self.assertTrue(csv_resp.content.startswith(b'\xef\xbb\xbf'))

        # Endpoints PWA
        manifest_resp = self.client.get(reverse('pwa_manifest'))
        self.assertEqual(manifest_resp.status_code, 200)
        self.assertIn('application/manifest+json', manifest_resp['Content-Type'])

        sw_resp = self.client.get(reverse('pwa_service_worker'))
        self.assertEqual(sw_resp.status_code, 200)
        self.assertIn('application/javascript', sw_resp['Content-Type'])

    def test_cancelar_venta_reingresa_stock_anula_cuotas_y_evita_doble_reposicion(self):
        self.client.force_login(self.user)
        # Crear venta a crédito de 2 unidades (stock 10 -> 8)
        self.client.post(
            reverse('ventas:venta_crear'),
            {
                'cliente': self.cliente.id,
                'vendedor': self.vendedor.id,
                'descuento': '0',
                'municipio': self.municipio.id,
                'zona': self.zona.id,
                'estado': 'pendiente',
                'tipo_venta': 'credito',
                'cuota_inicial': '40000.00',
                'numero_cuotas': '2',
                'periodicidad': 'semanal',
                'producto[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
        )
        venta = Venta.objects.latest('id')
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 8)
        self.assertEqual(venta.cuotas.count(), 2)

        # Cancelar sin motivo debe fallar
        resp_sin_motivo = self.client.post(reverse('ventas:venta_cancelar', args=[venta.pk]), {'motivo_cancelacion': '  '})
        self.assertEqual(resp_sin_motivo.status_code, 200)
        venta.refresh_from_db()
        self.assertEqual(venta.estado, 'pendiente')

        # Cancelar con motivo reingresa stock (8 -> 10), anula cuotas y marca cancelada
        resp_ok = self.client.post(
            reverse('ventas:venta_cancelar', args=[venta.pk]),
            {'motivo_cancelacion': 'Devolución por garantía de motor'},
        )
        self.assertRedirects(resp_ok, reverse('ventas:venta_detalle', args=[venta.pk]))
        venta.refresh_from_db()
        self.inventario.refresh_from_db()
        self.assertEqual(venta.estado, 'cancelada')
        self.assertEqual(venta.saldo_pendiente, Decimal('0.00'))
        self.assertEqual(venta.motivo_cancelacion, 'Devolución por garantía de motor')
        self.assertIsNotNone(venta.fecha_cancelacion)
        self.assertEqual(self.inventario.cantidad, 10)
        self.assertEqual(venta.cuotas.count(), 0)
        self.assertTrue(
            MovimientoInventario.objects.filter(
                venta=venta, tipo='devolucion_venta', cantidad=2, stock_anterior=8, stock_nuevo=10
            ).exists()
        )

        # Intentar cancelar por segunda vez NO vuelve a sumar stock
        self.client.post(reverse('ventas:venta_cancelar', args=[venta.pk]), {'motivo_cancelacion': 'Otro'})
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 10)

        # Eliminar una venta ya cancelada NO vuelve a sumar stock
        self.client.post(reverse('ventas:venta_eliminar', args=[venta.pk]))
        self.inventario.refresh_from_db()
        self.assertEqual(self.inventario.cantidad, 10)

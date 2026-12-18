import tempfile
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from empleados.models import Empleado
from inventario.models import Bodega, Municipio
from zonas.models import Zona
from .models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro


class CobrosFase1Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cobro_user', password='secretpassword123')
        self.municipio = Municipio.objects.create(nombre='Cereté')
        self.bodega = Bodega.objects.create(nombre='Bodega Cereté', municipio=self.municipio)
        self.cobrador = Empleado.objects.create(
            identificacion='9001',
            nombre='Mario',
            apellido='Ruiz',
            tipo='cobrador',
        )
        self.zona = Zona.objects.create(
            nombre='Centro',
            municipio='Cereté',
            cobrador_asignado=self.cobrador,
            bodega=self.bodega,
        )
        self.cliente = Cliente.objects.create(
            identificacion='8001',
            nombre='Sofía',
            apellido='Díaz',
            codeudor='Juan',
            telefono='3005556677',
            direccion='Calle 5',
            zona=self.zona,
            municipio=self.municipio,
        )
        self.ruta = RutaCobro.objects.create(
            nombre='Ruta Lunes',
            municipio=self.municipio,
            zona=self.zona,
            cobrador=self.cobrador,
            fecha_programada=timezone.localdate(),
        )
        self.cuota = Cuota.objects.create(
            cliente=self.cliente,
            monto=Decimal('50000.00'),
            fecha_vencimiento=timezone.localdate() + timedelta(days=7),
            pagado=False,
        )
        self.pago = Pago.objects.create(
            cuota=self.cuota,
            cobrador=self.cobrador,
            monto_pagado=Decimal('25000.00'),
            metodo_pago='efectivo',
            observaciones='Abono inicial',
        )

    def test_todas_las_vistas_cobros_requieren_login(self):
        urls = [
            reverse('bonanza_cobros:ruta_list'),
            reverse('bonanza_cobros:ruta_create'),
            reverse('bonanza_cobros:ruta_update', args=[self.ruta.pk]),
            reverse('bonanza_cobros:ruta_delete', args=[self.ruta.pk]),
            reverse('bonanza_cobros:cuota_list'),
            reverse('bonanza_cobros:cuota_create'),
            reverse('bonanza_cobros:cuota_update', args=[self.cuota.pk]),
            reverse('bonanza_cobros:cuota_delete', args=[self.cuota.pk]),
            reverse('bonanza_cobros:pago_list'),
            reverse('bonanza_cobros:pago_create'),
            reverse('bonanza_cobros:pago_update', args=[self.pago.pk]),
            reverse('bonanza_cobros:pago_delete', args=[self.pago.pk]),
            reverse('bonanza_cobros:pago_recibo', args=[self.pago.pk]),
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f'{url} debe requerir login')
            self.assertIn('/account/login/', resp['Location'])

    def test_listas_cobros_muestran_campos_reales(self):
        self.client.force_login(self.user)

        ruta_resp = self.client.get(reverse('bonanza_cobros:ruta_list'))
        self.assertEqual(ruta_resp.status_code, 200)
        self.assertContains(ruta_resp, 'Ruta Lunes')

        cuota_resp = self.client.get(reverse('bonanza_cobros:cuota_list'))
        self.assertEqual(cuota_resp.status_code, 200)
        self.assertContains(cuota_resp, '50000')
        self.assertContains(cuota_resp, 'Pendiente')

        pago_resp = self.client.get(reverse('bonanza_cobros:pago_list'))
        self.assertEqual(pago_resp.status_code, 200)
        self.assertContains(pago_resp, '25000')
        self.assertContains(pago_resp, 'Efectivo')

    def test_eliminar_cuota_con_pagos_no_lanza_error_500(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('bonanza_cobros:cuota_delete', args=[self.cuota.pk]))
        self.assertRedirects(resp, reverse('bonanza_cobros:cuota_list'))
        self.assertTrue(Cuota.objects.filter(pk=self.cuota.pk).exists())

    def test_pago_rechaza_sobrepago_y_salda_cuota_al_completar(self):
        self.client.force_login(self.user)
        # Quedan $25,000 de saldo. Intentar pagar $30,000 debe rechazarse.
        resp_fail = self.client.post(
            reverse('bonanza_cobros:pago_create'),
            {
                'cuota': self.cuota.id,
                'cobrador': self.cobrador.id,
                'monto_pagado': '30000.00',
                'metodo_pago': 'efectivo',
                'fecha_pago': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
            },
        )
        self.assertEqual(resp_fail.status_code, 200)
        self.assertContains(resp_fail, 'excede el saldo pendiente')

        # Pagar exactamente los $25,000 restantes salda la cuota
        resp_ok = self.client.post(
            reverse('bonanza_cobros:pago_create'),
            {
                'cuota': self.cuota.id,
                'cobrador': self.cobrador.id,
                'monto_pagado': '25000.00',
                'metodo_pago': 'nequi',
                'comprobante': 'NEQ-9981',
                'fecha_pago': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
            },
        )
        self.assertRedirects(resp_ok, reverse('bonanza_cobros:pago_list'))
        self.cuota.refresh_from_db()
        self.assertTrue(self.cuota.pagado)
        self.assertEqual(self.cuota.saldo_pendiente, Decimal('0.00'))

    def test_recibo_pago_y_filtros_cuotas(self):
        self.client.force_login(self.user)
        # Crear cuota vencida
        Cuota.objects.create(
            cliente=self.cliente,
            monto=Decimal('15000.00'),
            fecha_vencimiento=timezone.localdate() - timedelta(days=5),
            pagado=False,
        )

        recibo_resp = self.client.get(reverse('bonanza_cobros:pago_recibo', args=[self.pago.pk]))
        self.assertEqual(recibo_resp.status_code, 200)
        self.assertContains(recibo_resp, 'Recibo de Caja')
        self.assertContains(recibo_resp, 'Sofía Díaz')

        vencidas_resp = self.client.get(reverse('bonanza_cobros:cuota_list') + '?estado=vencidas')
        self.assertEqual(vencidas_resp.status_code, 200)
        self.assertContains(vencidas_resp, '15000')
        self.assertNotContains(vencidas_resp, '50000.00')

    def test_hoja_de_ruta_diaria_y_retorno_tras_cobro(self):
        self.client.force_login(self.user)
        hoja_url = reverse('bonanza_cobros:ruta_hoja', args=[self.ruta.pk])
        resp = self.client.get(hoja_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Hoja de Ruta: Ruta Lunes')
        self.assertContains(resp, 'Sofía Díaz')
        self.assertEqual(resp.context['total_por_cobrar'], Decimal('25000.00'))

        # Registrar pago con next=hoja_url vuelve directo a la hoja de ruta
        pago_resp = self.client.post(
            reverse('bonanza_cobros:pago_create'),
            {
                'cuota': self.cuota.id,
                'cobrador': self.cobrador.id,
                'monto_pagado': '25000.00',
                'metodo_pago': 'efectivo',
                'fecha_pago': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                'next': hoja_url,
            },
        )
        self.assertRedirects(pago_resp, hoja_url)
        self.cuota.refresh_from_db()
        self.assertTrue(self.cuota.pagado)

    def test_optimizador_ruta_reduce_distancia_y_genera_url_google_maps(self):
        from .routing import construir_url_google_maps, distancia_haversine_km, optimizar_paradas

        # Puntos en línea recta desordenados desde (8.70, -75.88) hacia el norte
        inicio = (8.7000, -75.8800)
        paradas_desordenadas = [
            {'id': 'lejos', 'lat': 8.7600, 'lon': -75.8800},
            {'id': 'cerca', 'lat': 8.7100, 'lon': -75.8800},
            {'id': 'medio', 'lat': 8.7350, 'lon': -75.8800},
        ]
        optimizadas = optimizar_paradas(paradas_desordenadas, punto_inicio=inicio)
        self.assertEqual([p['id'] for p in optimizadas], ['cerca', 'medio', 'lejos'])
        self.assertGreater(distancia_haversine_km(8.70, -75.88, 8.76, -75.88), 5.0)

        gmaps_url = construir_url_google_maps(optimizadas, punto_inicio=inicio)
        self.assertIn('https://www.google.com/maps/dir/?', gmaps_url)
        self.assertIn('waypoints=', gmaps_url)

    def test_hoja_ruta_ordena_paradas_con_gps_y_separa_sin_gps(self):
        self.client.force_login(self.user)
        # El abono inicial de setUp fue ayer para que Sofía siga pendiente hoy
        self.pago.fecha_pago = timezone.now() - timedelta(days=1)
        self.pago.save(update_fields=['fecha_pago'])
        # Cliente principal (Sofía) tiene GPS lejano
        self.cliente.latitud = Decimal('8.7600000')
        self.cliente.longitud = Decimal('-75.8800000')
        self.cliente.save()

        # Segundo cliente con GPS cercano al punto de inicio
        cliente_cerca = Cliente.objects.create(
            identificacion='8002',
            nombre='Carlos',
            apellido='Cerca',
            codeudor='Luis',
            telefono='3001112233',
            direccion='Calle 1',
            zona=self.zona,
            municipio=self.municipio,
            latitud=Decimal('8.7100000'),
            longitud=Decimal('-75.8800000'),
        )
        Cuota.objects.create(
            cliente=cliente_cerca,
            monto=Decimal('30000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )

        # Tercer cliente sin GPS
        cliente_sin_gps = Cliente.objects.create(
            identificacion='8003',
            nombre='Sin',
            apellido='Mapa',
            codeudor='Ana',
            telefono='3002223344',
            direccion='Vereda X',
            zona=self.zona,
            municipio=self.municipio,
        )
        Cuota.objects.create(
            cliente=cliente_sin_gps,
            monto=Decimal('20000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )

        hoja_url = reverse('bonanza_cobros:ruta_hoja', args=[self.ruta.pk]) + '?origin_lat=8.7000&origin_lon=-75.8800'
        resp = self.client.get(hoja_url)
        self.assertEqual(resp.status_code, 200)
        paradas = resp.context['paradas_ordenadas']
        self.assertEqual(len(paradas), 2)
        self.assertEqual(paradas[0]['cliente'].id, cliente_cerca.id)
        self.assertEqual(paradas[1]['cliente'].id, self.cliente.id)
        self.assertEqual(len(resp.context['paradas_sin_gps']), 1)
        self.assertEqual(resp.context['paradas_sin_gps'][0]['cliente'].id, cliente_sin_gps.id)
        self.assertIn('google.com/maps/dir', resp.context['google_maps_url'])

    def test_ruta_dinamica_excluye_gestionados_hoy_por_pago_o_promesa(self):
        self.client.force_login(self.user)
        # Sofía ya tiene self.pago registrado HOY -> debe quedar como gestionada hoy (fuera de paradas pendientes)
        self.cliente.latitud = Decimal('8.7600000')
        self.cliente.longitud = Decimal('-75.8800000')
        self.cliente.save()

        # Cliente 2 con promesa de pago hoy -> también sale del recorrido pendiente
        cliente_promesa = Cliente.objects.create(
            identificacion='8010',
            nombre='Jorge',
            apellido='Promesa',
            codeudor='Luis',
            telefono='3003334455',
            direccion='Calle 2',
            zona=self.zona,
            municipio=self.municipio,
            latitud=Decimal('8.7200000'),
            longitud=Decimal('-75.8800000'),
        )
        cuota_prom = Cuota.objects.create(
            cliente=cliente_promesa,
            monto=Decimal('40000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )
        VisitaCobro.objects.create(
            ruta=self.ruta,
            cliente=cliente_promesa,
            cuota=cuota_prom,
            cobrador=self.cobrador,
            resultado='promesa_pago',
            fecha_promesa=timezone.localdate() + timedelta(days=3),
            observaciones='Paga el lunes',
        )

        # Cliente 3 sin gestionar hoy -> único que debe quedar en el recorrido dinámico pendiente
        cliente_pend = Cliente.objects.create(
            identificacion='8011',
            nombre='Lucía',
            apellido='Pendiente',
            codeudor='Ana',
            telefono='3004445566',
            direccion='Calle 3',
            zona=self.zona,
            municipio=self.municipio,
            latitud=Decimal('8.7300000'),
            longitud=Decimal('-75.8800000'),
        )
        Cuota.objects.create(
            cliente=cliente_pend,
            monto=Decimal('35000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )

        resp = self.client.get(reverse('bonanza_cobros:ruta_hoja', args=[self.ruta.pk]))
        self.assertEqual(resp.status_code, 200)
        paradas = resp.context['paradas_ordenadas']
        self.assertEqual(len(paradas), 1)
        self.assertEqual(paradas[0]['cliente'].id, cliente_pend.id)
        self.assertEqual(resp.context['clientes_gestionados_count'], 2)
        self.assertEqual(resp.context['clientes_pendientes'], 1)
        self.assertEqual(resp.context['progreso_jornada_pct'], 67)

    def test_enlaces_whatsapp_recibo_y_recordatorio(self):
        from .whatsapp import normalizar_telefono_whatsapp, url_whatsapp_recibo, url_whatsapp_recordatorio_cuota

        self.assertEqual(normalizar_telefono_whatsapp('300 555-6677'), '573005556677')
        wa_recibo = url_whatsapp_recibo(self.pago)
        self.assertTrue(wa_recibo.startswith('https://wa.me/573005556677?text='))
        self.assertIn('Inversiones%20Bonanza', wa_recibo)

        wa_cuota = url_whatsapp_recordatorio_cuota(self.cuota)
        self.assertTrue(wa_cuota.startswith('https://wa.me/573005556677?text='))

        self.client.force_login(self.user)
        recibo_resp = self.client.get(reverse('bonanza_cobros:pago_recibo', args=[self.pago.pk]))
        self.assertContains(recibo_resp, 'https://wa.me/573005556677')

    def test_cierre_caja_calcula_totales_y_aprobacion_admin(self):
        self.client.force_login(self.user)
        # Ya existe self.pago de $25,000 en efectivo hoy; agregamos $15,000 por Nequi hoy
        Pago.objects.create(
            cuota=self.cuota,
            cobrador=self.cobrador,
            monto_pagado=Decimal('15000.00'),
            metodo_pago='nequi',
        )
        hoy = timezone.localdate().isoformat()

        # API de resumen en tiempo real
        api_resp = self.client.get(
            reverse('bonanza_cobros:cierre_resumen_api'),
            {'cobrador_id': self.cobrador.id, 'fecha': hoy},
        )
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['total_efectivo'], 25000.0)
        self.assertEqual(data['total_digital'], 15000.0)
        self.assertEqual(data['total_recaudado'], 40000.0)

        # Crear cierre con $5,000 de gastos y $19,000 entregados (faltante -$1,000)
        resp = self.client.post(
            reverse('bonanza_cobros:cierre_create'),
            {
                'cobrador': self.cobrador.id,
                'fecha': hoy,
                'gastos_ruta': '5000.00',
                'efectivo_entregado': '19000.00',
                'observaciones': 'Gasolina moto',
            },
        )
        self.assertRedirects(resp, reverse('bonanza_cobros:cierre_list'))
        cierre = CierreCaja.objects.get(cobrador=self.cobrador, fecha=timezone.localdate())
        self.assertEqual(cierre.total_efectivo, Decimal('25000.00'))
        self.assertEqual(cierre.total_digital, Decimal('15000.00'))
        self.assertEqual(cierre.efectivo_esperado, Decimal('20000.00'))
        self.assertEqual(cierre.diferencia, Decimal('-1000.00'))
        self.assertEqual(cierre.estado, 'pendiente')

        # Aprobar cierre
        aprob_resp = self.client.post(
            reverse('bonanza_cobros:cierre_cambiar_estado', args=[cierre.pk]),
            {'estado': 'aprobado'},
        )
        self.assertRedirects(aprob_resp, reverse('bonanza_cobros:cierre_list'))
        cierre.refresh_from_db()
        self.assertEqual(cierre.estado, 'aprobado')
        self.assertEqual(cierre.aprobado_por, self.user)

    def test_registro_visita_promesa_pago_y_visualizacion(self):
        self.client.force_login(self.user)
        hoja_url = reverse('bonanza_cobros:ruta_hoja', args=[self.ruta.pk])

        # Promesa de pago sin fecha_promesa falla validación
        resp_fail = self.client.post(
            reverse('bonanza_cobros:visita_create'),
            {
                'ruta': self.ruta.id,
                'cliente': self.cliente.id,
                'cuota': self.cuota.id,
                'cobrador': self.cobrador.id,
                'resultado': 'promesa_pago',
                'observaciones': 'Paga el viernes',
            },
        )
        self.assertEqual(resp_fail.status_code, 200)
        self.assertEqual(VisitaCobro.objects.count(), 0)

        # Con fecha_promesa guarda y redirige a la hoja de ruta
        promesa = (timezone.localdate() + timedelta(days=2)).isoformat()
        resp_ok = self.client.post(
            reverse('bonanza_cobros:visita_create'),
            {
                'ruta': self.ruta.id,
                'cliente': self.cliente.id,
                'cuota': self.cuota.id,
                'cobrador': self.cobrador.id,
                'resultado': 'promesa_pago',
                'fecha_promesa': promesa,
                'observaciones': 'Acordado pago en efectivo',
                'next': hoja_url,
            },
        )
        self.assertRedirects(resp_ok, hoja_url)
        self.assertEqual(VisitaCobro.objects.count(), 1)
        self.assertContains(self.client.get(hoja_url), 'Acordado pago en efectivo')
        self.assertContains(
            self.client.get(reverse('bonanza_clientes:cliente_detail', args=[self.cliente.pk])),
            'Acordado pago en efectivo',
        )

    def test_pago_con_gps_y_evidencia_valida_e_invalida(self):
        self.client.force_login(self.user)
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # 1. Extensión inválida (.exe) debe ser rechazada
                mal_archivo = SimpleUploadedFile('virus.exe', b'bad', content_type='application/octet-stream')
                resp_bad = self.client.post(
                    reverse('bonanza_cobros:pago_create'),
                    {
                        'cuota': self.cuota.id,
                        'cobrador': self.cobrador.id,
                        'monto_pagado': '10000.00',
                        'metodo_pago': 'nequi',
                        'fecha_pago': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                        'evidencia': mal_archivo,
                    },
                )
                self.assertEqual(resp_bad.status_code, 200)
                self.assertContains(resp_bad, 'Formato no permitido')

                # 2. Imagen válida (.png) + GPS se guarda y muestra en recibo y lista
                buen_archivo = SimpleUploadedFile('nequi_recibo.png', b'\x89PNG\r\n\x1a\nfake', content_type='image/png')
                resp_ok = self.client.post(
                    reverse('bonanza_cobros:pago_create'),
                    {
                        'cuota': self.cuota.id,
                        'cobrador': self.cobrador.id,
                        'monto_pagado': '10000.00',
                        'metodo_pago': 'nequi',
                        'comprobante': 'NEQ-777',
                        'fecha_pago': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                        'latitud': '8.7479840',
                        'longitud': '-75.8814280',
                        'evidencia': buen_archivo,
                    },
                )
                self.assertRedirects(resp_ok, reverse('bonanza_cobros:pago_list'))
                pago_nuevo = Pago.objects.latest('id')
                self.assertTrue(bool(pago_nuevo.evidencia))
                self.assertTrue(pago_nuevo.evidencia_es_imagen)
                self.assertEqual(pago_nuevo.latitud, Decimal('8.7479840'))

                recibo_resp = self.client.get(reverse('bonanza_cobros:pago_recibo', args=[pago_nuevo.pk]))
                self.assertContains(recibo_resp, 'Evidencia / Comprobante Adjunto')
                self.assertContains(recibo_resp, 'Ver en mapa')

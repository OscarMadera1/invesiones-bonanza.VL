from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from proveedores.models import Proveedor
from .models import Bodega, Categoria, InventarioBodega, MovimientoInventario, Municipio, Producto


class InventarioFase1Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='inv_user', password='secretpassword123')
        self.client.force_login(self.user)
        self.categoria = Categoria.objects.create(nombre='Hogar')
        self.municipio = Municipio.objects.create(nombre='Sincelejo')
        self.bodega = Bodega.objects.create(nombre='Bodega 1', municipio=self.municipio)
        self.proveedor = Proveedor.objects.create(
            codigo='PRV-01',
            nombre='Distribuidora',
            direccion='Cra 10',
            telefono='3011112233',
        )
        self.producto = Producto.objects.create(
            nombre='Plancha',
            categoria=self.categoria,
            descripcion='Plancha a vapor',
            precio=Decimal('50000.00'),
            precio_venta=Decimal('75000.00'),
            proveedor=self.proveedor,
        )

    def test_borrados_requieren_post_y_no_rompen_confirm_delete(self):
        item = InventarioBodega.objects.create(
            bodega=self.bodega,
            producto=self.producto,
            cantidad=5,
            cantidad_minima=2,
        )
        delete_urls = [
            reverse('inventario:eliminar_producto', args=[self.producto.id]),
            reverse('inventario:eliminar_categoria', args=[self.categoria.id]),
            reverse('inventario:eliminar_municipio', args=[self.municipio.id]),
            reverse('inventario:eliminar_bodega', args=[self.bodega.id]),
            reverse('inventario:eliminar_inventario_bodega', args=[self.bodega.id, item.id]),
        ]
        for url in delete_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'GET {url} debe mostrar confirmación')

        # Nada debe haberse borrado por GET
        self.assertTrue(Producto.objects.filter(pk=self.producto.pk).exists())
        self.assertTrue(Categoria.objects.filter(pk=self.categoria.pk).exists())
        self.assertTrue(InventarioBodega.objects.filter(pk=item.pk).exists())

    def test_eliminar_categoria_protegida_y_libre(self):
        # Con producto asociado: no falla con 500
        resp = self.client.post(reverse('inventario:eliminar_categoria', args=[self.categoria.id]))
        self.assertRedirects(resp, reverse('inventario:lista_categorias'))
        self.assertTrue(Categoria.objects.filter(pk=self.categoria.pk).exists())

        # Categoría libre: se elimina y redirige correctamente
        cat_libre = Categoria.objects.create(nombre='Temporal')
        resp_ok = self.client.post(reverse('inventario:eliminar_categoria', args=[cat_libre.id]))
        self.assertRedirects(resp_ok, reverse('inventario:lista_categorias'))
        self.assertFalse(Categoria.objects.filter(pk=cat_libre.pk).exists())

    def test_crear_inventario_duplicado_no_lanza_integrity_error(self):
        InventarioBodega.objects.create(
            bodega=self.bodega,
            producto=self.producto,
            cantidad=5,
            cantidad_minima=1,
        )
        resp = self.client.post(
            reverse('inventario:crear_inventario_bodega', args=[self.bodega.id]),
            {
                'producto': self.producto.id,
                'cantidad': 3,
                'cantidad_minima': 1,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'ya está registrado')

    def test_listas_inventario_renderizan_correctamente(self):
        self.assertEqual(self.client.get(reverse('inventario:lista_productos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('inventario:lista_categorias')).status_code, 200)
        self.assertEqual(self.client.get(reverse('inventario:lista_bodegas')).status_code, 200)
        mun_resp = self.client.get(reverse('inventario:lista_municipios'))
        self.assertEqual(mun_resp.status_code, 200)
        self.assertContains(mun_resp, reverse('inventario:eliminar_municipio', args=[self.municipio.id]))
        self.assertEqual(self.client.get(reverse('inventario:inventario_bodega', args=[self.bodega.id])).status_code, 200)

    def test_movimientos_entrada_ajuste_y_traslado_entre_bodegas(self):
        bodega2 = Bodega.objects.create(nombre='Bodega 2', municipio=self.municipio)

        # 1. Entrada de 10 unidades en bodega 1
        resp_ent = self.client.post(
            reverse('inventario:registrar_movimiento'),
            {
                'operacion': 'entrada',
                'bodega': self.bodega.id,
                'producto': self.producto.id,
                'cantidad': 10,
                'observacion': 'Compra inicial',
            },
        )
        self.assertRedirects(resp_ent, reverse('inventario:lista_movimientos'))
        inv1 = InventarioBodega.objects.get(bodega=self.bodega, producto=self.producto)
        self.assertEqual(inv1.cantidad, 10)
        self.assertTrue(MovimientoInventario.objects.filter(tipo='entrada', stock_nuevo=10).exists())

        # 2. Traslado de 4 unidades hacia bodega 2 (se crea registro en bodega 2 automáticamente)
        resp_tras = self.client.post(
            reverse('inventario:registrar_movimiento'),
            {
                'operacion': 'traslado',
                'bodega': self.bodega.id,
                'bodega_destino': bodega2.id,
                'producto': self.producto.id,
                'cantidad': 4,
                'observacion': 'Abastecimiento sucursal',
            },
        )
        self.assertRedirects(resp_tras, reverse('inventario:lista_movimientos'))
        inv1.refresh_from_db()
        inv2 = InventarioBodega.objects.get(bodega=bodega2, producto=self.producto)
        self.assertEqual(inv1.cantidad, 6)
        self.assertEqual(inv2.cantidad, 4)
        self.assertTrue(MovimientoInventario.objects.filter(tipo='traslado_salida', bodega=self.bodega, cantidad=4).exists())
        self.assertTrue(MovimientoInventario.objects.filter(tipo='traslado_entrada', bodega=bodega2, cantidad=4).exists())

        # 3. Traslado con stock insuficiente se rechaza sin alterar stock
        resp_fail = self.client.post(
            reverse('inventario:registrar_movimiento'),
            {
                'operacion': 'traslado',
                'bodega': self.bodega.id,
                'bodega_destino': bodega2.id,
                'producto': self.producto.id,
                'cantidad': 50,
            },
        )
        self.assertEqual(resp_fail.status_code, 200)
        self.assertContains(resp_fail, 'Stock insuficiente')
        inv1.refresh_from_db()
        self.assertEqual(inv1.cantidad, 6)

        # 4. Ajuste manual a 12 unidades y renderizado de lista de movimientos
        resp_aj = self.client.post(
            reverse('inventario:registrar_movimiento'),
            {
                'operacion': 'ajuste',
                'bodega': self.bodega.id,
                'producto': self.producto.id,
                'cantidad': 12,
                'observacion': 'Conteo físico',
            },
        )
        self.assertRedirects(resp_aj, reverse('inventario:lista_movimientos'))
        inv1.refresh_from_db()
        self.assertEqual(inv1.cantidad, 12)
        self.assertEqual(self.client.get(reverse('inventario:lista_movimientos')).status_code, 200)

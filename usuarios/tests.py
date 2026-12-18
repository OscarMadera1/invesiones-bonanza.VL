from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from cobros.models import Cuota, RutaCobro
from empleados.models import Empleado
from inventario.models import Bodega, Categoria, InventarioBodega, Municipio, Producto
from proveedores.models import Proveedor
from ventas.models import Venta
from zonas.models import Zona


class RolesYPermisosFase3Tests(TestCase):
    def setUp(self):
        self.user_admin = User.objects.create_superuser(
            username='superadmin', email='admin@test.com', password='secretpassword123'
        )
        self.user_vendedor = User.objects.create_user(username='vend1', password='secretpassword123')
        self.user_cobrador = User.objects.create_user(username='cobr1', password='secretpassword123')
        self.user_inactivo = User.objects.create_user(username='inact1', password='secretpassword123')

        self.municipio = Municipio.objects.create(nombre='Montería')
        self.bodega = Bodega.objects.create(nombre='Bodega Norte', municipio=self.municipio)
        self.vendedor = Empleado.objects.create(
            usuario=self.user_vendedor,
            identificacion='V001',
            nombre='Andrés',
            apellido='Vendedor',
            tipo='vendedor',
            activo=True,
        )
        self.otro_vendedor = Empleado.objects.create(
            identificacion='V002',
            nombre='Otro',
            apellido='Vendedor',
            tipo='vendedor',
            activo=True,
        )
        self.cobrador = Empleado.objects.create(
            usuario=self.user_cobrador,
            identificacion='C001',
            nombre='Laura',
            apellido='Cobrador',
            tipo='cobrador',
            activo=True,
        )
        self.inactivo = Empleado.objects.create(
            usuario=self.user_inactivo,
            identificacion='I001',
            nombre='Inactivo',
            apellido='User',
            tipo='vendedor',
            activo=False,
        )
        self.zona = Zona.objects.create(
            nombre='Zona A',
            municipio='Montería',
            cobrador_asignado=self.cobrador,
            bodega=self.bodega,
        )
        self.cliente = Cliente.objects.create(
            identificacion='CL001',
            nombre='Marta',
            apellido='López',
            codeudor='Jorge',
            telefono='3009998877',
            direccion='Cra 1 # 2-3',
            zona=self.zona,
            municipio=self.municipio,
        )
        self.categoria = Categoria.objects.create(nombre='Cocina')
        self.proveedor = Proveedor.objects.create(
            codigo='P01', nombre='Prov', direccion='Calle 1', telefono='3001112222'
        )
        self.producto = Producto.objects.create(
            nombre='Olla',
            categoria=self.categoria,
            descripcion='Olla presión',
            precio=Decimal('60000.00'),
            precio_venta=Decimal('90000.00'),
            proveedor=self.proveedor,
        )
        InventarioBodega.objects.create(
            bodega=self.bodega, producto=self.producto, cantidad=10, cantidad_minima=2
        )
        self.venta_propia = Venta.objects.create(
            cliente=self.cliente,
            vendedor=self.vendedor,
            municipio=self.municipio,
            zona=self.zona,
            total=Decimal('90000.00'),
            estado='finalizada',
        )
        self.venta_ajena = Venta.objects.create(
            cliente=self.cliente,
            vendedor=self.otro_vendedor,
            municipio=self.municipio,
            zona=self.zona,
            total=Decimal('180000.00'),
            estado='finalizada',
        )
        self.ruta = RutaCobro.objects.create(
            nombre='Ruta Martes',
            municipio=self.municipio,
            zona=self.zona,
            cobrador=self.cobrador,
            fecha_programada=timezone.localdate(),
        )
        self.cuota = Cuota.objects.create(
            cliente=self.cliente,
            monto=Decimal('45000.00'),
            fecha_vencimiento=timezone.localdate(),
            pagado=False,
        )

    def test_permisos_y_alcance_vendedor(self):
        self.client.force_login(self.user_vendedor)

        # Permitido: ventas (solo las propias), clientes, consulta productos
        resp_ventas = self.client.get(reverse('ventas:venta_list'))
        self.assertEqual(resp_ventas.status_code, 200)
        self.assertEqual(list(resp_ventas.context['ventas']), [self.venta_propia])
        self.assertEqual(self.client.get(reverse('bonanza_clientes:cliente_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('inventario:lista_productos')).status_code, 200)

        # Venta ajena devuelve 404 por scoping de queryset
        self.assertEqual(self.client.get(reverse('ventas:venta_detalle', args=[self.venta_ajena.pk])).status_code, 404)

        # Bloqueado (403): admin/cobros/movimientos/eliminar venta
        self.assertEqual(self.client.get(reverse('empleados:lista_empleados')).status_code, 403)
        self.assertEqual(self.client.get(reverse('proveedores:lista_proveedores')).status_code, 403)
        self.assertEqual(self.client.get(reverse('zonas:lista_zonas')).status_code, 403)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:pago_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('inventario:lista_movimientos')).status_code, 403)
        self.assertEqual(self.client.get(reverse('reportes_panel')).status_code, 403)
        self.assertEqual(self.client.get(reverse('ventas:venta_cancelar', args=[self.venta_propia.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('ventas:venta_eliminar', args=[self.venta_propia.pk])).status_code, 403)

    def test_permisos_y_alcance_cobrador(self):
        self.client.force_login(self.user_cobrador)

        # Permitido: rutas, hoja de ruta, cuotas, pagos, estado cuenta cliente
        self.assertEqual(self.client.get(reverse('bonanza_cobros:ruta_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:ruta_hoja', args=[self.ruta.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:cuota_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:pago_create')).status_code, 200)
        self.assertEqual(self.client.get(reverse('bonanza_clientes:cliente_detail', args=[self.cliente.pk])).status_code, 200)

        # Bloqueado (403): ventas, empleados, inventario, crear rutas/cuotas
        self.assertEqual(self.client.get(reverse('ventas:venta_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('empleados:lista_empleados')).status_code, 403)
        self.assertEqual(self.client.get(reverse('inventario:lista_productos')).status_code, 403)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:ruta_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('bonanza_cobros:cuota_create')).status_code, 403)

    def test_empleado_inactivo_bloqueado(self):
        self.client.force_login(self.user_inactivo)
        self.assertEqual(self.client.get(reverse('ventas:venta_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('bonanza_clientes:cliente_list')).status_code, 403)

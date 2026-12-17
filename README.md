# Inversiones Bonanza — Aplicativo Web de Ventas y Cobros Puerta a Puerta

Aplicación web en **Django 5.2** para la gestión integral de ventas (contado y crédito), inventario multi-bodega, cartera de cuotas, rutas de cobro diario y recaudo puerta a puerta.

## Módulos principales

- `inversiones_bonanza/`: Configuración principal y **Dashboard Financiero** (KPIs diarios/mensuales, cartera al día vs. en mora, gráficos Chart.js y alertas de stock mínimo).
- `clientes/`: Gestión de clientes y **Estado de Cuenta por Cliente** (compras, abonos, saldo pendiente, mora e historial de pagos).
- `ventas/`: Registro de ventas de **contado y crédito**, cálculo autoritativo de precios/descuentos en servidor, stock en tiempo real por bodega, generación automática de plan de cuotas y **Mapa de Ventas** (Leaflet + Chart.js).
- `cobros/`: Gestión de **Rutas de Cobro**, **Hoja de Ruta Diaria imprimible**, **Cuotas** con filtros de cartera, **Pagos/Abonos parciales** con validación de saldo y **Recibo de Caja imprimible**.
- `inventario/`: Productos, categorías, municipios, bodegas, inventario por bodega con alertas de stock bajo e **Historial de Movimientos de Inventario** (entradas, salidas por venta, devoluciones, ajustes y traslados entre bodegas).
- `empleados/`, `proveedores/`, `zonas/`: Administración operativa y vínculo de empleados con usuarios del sistema.
- `usuarios/`: Control de acceso por roles (`admin`, `vendedor`, `cobrador`).

## Roles del sistema

| Rol | Cómo se asigna | Permisos principales |
|---|---|---|
| **Admin** | Superusuario, `is_staff=True` o usuario sin `Empleado` vinculado | Acceso completo a todos los módulos, catálogos, movimientos y eliminaciones. |
| **Vendedor** | Usuario vinculado a `Empleado(tipo='vendedor', activo=True)` | Dashboard, Clientes (crear/editar/ver), Ventas propias, Mapa de Ventas y consulta de inventario. |
| **Cobrador** | Usuario vinculado a `Empleado(tipo='cobrador', activo=True)` | Dashboard, Clientes (consulta y estado de cuenta), sus Rutas y Hoja de Ruta Diaria, Cuotas de sus zonas, registro de Pagos y Recibos. |

## Instalación y ejecución local

1. Clona el repositorio e instala las dependencias con `pipenv`:
   ```bash
   git clone https://github.com/OscarMadera1/invesiones-bonanza.VL.git
   cd invesiones-bonanza.VL
   pipenv sync
   ```
2. Aplica migraciones y crea un superusuario si es necesario:
   ```bash
   pipenv run python manage.py migrate
   pipenv run python manage.py createsuperuser
   ```
3. Inicia el servidor de desarrollo:
   ```bash
   pipenv run python manage.py runserver
   ```

## Variables de entorno para producción

Copia `.env.example` y define en tu servidor:
- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DJANGO_EMAIL_BACKEND`

Ejecuta `pipenv run python manage.py collectstatic` antes de desplegar.

## Pruebas automatizadas

```bash
pipenv run python manage.py check
pipenv run python manage.py test -v 2
```

## Licencia

MIT.

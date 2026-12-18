# Inversiones Bonanza — App Móvil Offline-First (React Native + Expo + SQLite)

Aplicación móvil para **Cobradores** y **Vendedores** con base de datos **SQLite nativa (`bonanza_offline.db`)** en el teléfono para operar 100% sin señal en campo y sincronizar la jornada con Django.

## Funcionalidades offline

- **Base SQLite local (`src/db/database.ts`):** guarda rutas, clientes con GPS, cuotas pendientes, catálogo de productos, stock por bodega y una cola de sincronización (`pagos_locales`, `visitas_locales`, `ventas_locales`).
- **Cobrador (`RutaCobroScreen`):**
  - Recorrido dinámico optimizado desde el GPS del celular (solo muestra paradas pendientes; al cobrar o registrar una promesa/novedad el cliente sale de los pendientes del día).
  - Enlace directo a **Google Maps** (navegación paso a paso) y **WhatsApp** (recordatorios y comprobantes).
  - Cobros con método de pago, captura de GPS y foto adjunta del comprobante.
- **Vendedor (`VentasScreen`):**
  - Registro de ventas de **contado o crédito** offline con alerta visual si el cliente está en mora, validación/descuento de stock local y cálculo de cuotas.
- **Sincronización idempotente (`SyncScreen`):**
  - Sube pagos, visitas y ventas por lotes (`POST /api/v1/sync/push/`) con `client_uuid` (nunca duplica si falla la señal), descarga datos actualizados (`GET /api/v1/sync/pull/`) y permite enviar el **Cierre de Caja Diario**.

## Cómo probar en tu celular (Android / iPhone)

1. **Inicia el servidor Django accesible en tu red Wi-Fi local** (en la raíz del proyecto):
   ```bash
   pipenv run python manage.py runserver 0.0.0.0:8000
   ```
   Averigua la IP local de tu Mac (ej. `ipconfig getifaddr en0`, algo como `192.168.1.25`).

2. **Inicia Expo desde `mobile/`:**
   ```bash
   cd mobile
   npm start
   ```
3. Instala **Expo Go** en tu Android o iPhone (en la misma red Wi-Fi), escanea el código QR y en la pantalla de Login ingresa:
   - **Servidor Django:** `http://<TU_IP_LOCAL>:8000`
   - **Usuario / Contraseña:** tu usuario de Cobrador, Vendedor o `admin`.

4. **Prueba offline real:** tras iniciar sesión y descargar la ruta, activa el **Modo Avión**, registra un cobro o promesa (verás que la ruta se actualiza al instante en SQLite), desactiva el Modo Avión y presiona **Sincronizar Jornada**.

## Generar APK instalable para Android

```bash
npm install -g eas-cli
eas login
eas build -p android --profile preview
```

import {
  getPendientesSync,
  getSession,
  marcarRegistroSync,
  savePullData,
} from '../db/database';
import { syncPullApi, syncPushApi } from './api';
import { fechaHoyIso } from '../utils/helpers';

export interface SyncOutcome {
  pushedSynced: number;
  pushedDuplicates: number;
  pushedErrors: number;
  errorMessages: string[];
  pulledClientes: number;
  pulledCuotas: number;
}

export async function ejecutarSincronizacionCompleta(): Promise<SyncOutcome> {
  const session = await getSession();
  if (!session) throw new Error('No hay sesión activa.');

  const pendientes = await getPendientesSync();
  let pushedSynced = 0;
  let pushedDuplicates = 0;
  let pushedErrors = 0;
  const errorMessages: string[] = [];

  const hayPendientes =
    pendientes.pagos.length > 0 || pendientes.visitas.length > 0 || pendientes.ventas.length > 0;

  if (hayPendientes) {
    const batch = {
      pagos: pendientes.pagos.map((p) => ({
        client_uuid: p.client_uuid,
        cuota_id: p.cuota_id,
        monto_pagado: p.monto_pagado,
        metodo_pago: p.metodo_pago,
        comprobante: p.comprobante,
        observaciones: p.observaciones,
        latitud: p.latitud,
        longitud: p.longitud,
        evidencia_base64: p.evidencia_base64,
        evidencia_nombre: p.evidencia_nombre,
        fecha_pago: p.fecha_pago,
      })),
      visitas: pendientes.visitas.map((v) => ({
        client_uuid: v.client_uuid,
        ruta_id: v.ruta_id,
        cliente_id: v.cliente_id,
        cuota_id: v.cuota_id,
        resultado: v.resultado,
        fecha_promesa: v.fecha_promesa,
        observaciones: v.observaciones,
        latitud: v.latitud,
        longitud: v.longitud,
        fecha_visita: v.fecha_visita,
      })),
      ventas: pendientes.ventas.map((v) => ({
        client_uuid: v.client_uuid,
        cliente_id: v.cliente_id,
        municipio_id: v.municipio_id,
        zona_id: v.zona_id,
        descuento: v.descuento,
        tipo_venta: v.tipo_venta,
        cuota_inicial: v.cuota_inicial,
        numero_cuotas: v.numero_cuotas,
        periodicidad: v.periodicidad,
        latitud: v.latitud,
        longitud: v.longitud,
        detalles: JSON.parse(v.detalles_json).map((d: any) => ({
          producto_id: d.producto_id,
          cantidad: d.cantidad,
        })),
      })),
    };

    const pushResp = await syncPushApi(session.server_url, session.token, batch);
    pushedSynced = pushResp.resumen?.synced || 0;
    pushedDuplicates = pushResp.resumen?.duplicates || 0;
    pushedErrors = pushResp.resumen?.errors || 0;

    for (const r of pushResp.resultados?.pagos || []) {
      if (r.status === 'synced' || r.status === 'duplicate') {
        await marcarRegistroSync('pagos_locales', r.client_uuid, r.server_id, null);
      } else {
        await marcarRegistroSync('pagos_locales', r.client_uuid, null, r.error || 'Error al sincronizar pago');
        errorMessages.push(`Pago: ${r.error}`);
      }
    }

    for (const r of pushResp.resultados?.visitas || []) {
      if (r.status === 'synced' || r.status === 'duplicate') {
        await marcarRegistroSync('visitas_locales', r.client_uuid, r.server_id, null);
      } else {
        await marcarRegistroSync('visitas_locales', r.client_uuid, null, r.error || 'Error al sincronizar visita');
        errorMessages.push(`Visita: ${r.error}`);
      }
    }

    for (const r of pushResp.resultados?.ventas || []) {
      if (r.status === 'synced' || r.status === 'duplicate') {
        await marcarRegistroSync('ventas_locales', r.client_uuid, r.server_id, null);
      } else {
        await marcarRegistroSync('ventas_locales', r.client_uuid, null, r.error || 'Error al sincronizar venta');
        errorMessages.push(`Venta: ${r.error}`);
      }
    }
  }

  // Luego descargar datos frescos para la jornada actual
  const pullData = await syncPullApi(session.server_url, session.token, fechaHoyIso());
  await savePullData(pullData);

  return {
    pushedSynced,
    pushedDuplicates,
    pushedErrors,
    errorMessages,
    pulledClientes: (pullData.clientes || []).length,
    pulledCuotas: (pullData.cuotas || []).length,
  };
}

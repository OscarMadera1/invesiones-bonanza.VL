import * as SQLite from 'expo-sqlite';
import {
  ClienteGestionadoHoy,
  ClienteLocal,
  CuotaLocal,
  InventarioLocal,
  MunicipioLocal,
  PagoLocal,
  ParadaRuta,
  ProductoLocal,
  RutaLocal,
  SessionInfo,
  UserInfo,
  VentaDetalleItem,
  VentaLocal,
  VisitaLocal,
  ZonaLocal,
} from '../types';
import { distanciaHaversineKm, fechaHoyIso } from '../utils/helpers';

let dbInstance: SQLite.SQLiteDatabase | null = null;

export async function getDb(): Promise<SQLite.SQLiteDatabase> {
  if (!dbInstance) {
    dbInstance = await SQLite.openDatabaseAsync('bonanza_offline.db');
  }
  return dbInstance;
}

export async function initDatabase(): Promise<void> {
  const db = await getDb();
  await db.execAsync(`
    PRAGMA journal_mode = WAL;

    CREATE TABLE IF NOT EXISTS session_info (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      server_url TEXT NOT NULL,
      token TEXT NOT NULL,
      user_json TEXT NOT NULL,
      last_sync_at TEXT,
      fecha_jornada TEXT
    );

    CREATE TABLE IF NOT EXISTS rutas (
      id INTEGER PRIMARY KEY,
      nombre TEXT NOT NULL,
      municipio_id INTEGER NOT NULL,
      municipio_nombre TEXT NOT NULL,
      zona_id INTEGER,
      zona_nombre TEXT NOT NULL,
      cobrador_id INTEGER NOT NULL,
      cobrador_nombre TEXT NOT NULL,
      fecha_programada TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS clientes (
      id INTEGER PRIMARY KEY,
      identificacion TEXT NOT NULL,
      nombre TEXT NOT NULL,
      apellido TEXT NOT NULL,
      codeudor TEXT NOT NULL,
      telefono TEXT NOT NULL,
      direccion TEXT NOT NULL,
      zona_id INTEGER,
      zona_nombre TEXT NOT NULL,
      municipio_id INTEGER,
      municipio_nombre TEXT NOT NULL,
      lat REAL,
      lon REAL,
      saldo_pendiente REAL NOT NULL DEFAULT 0,
      en_mora INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS cuotas (
      id INTEGER PRIMARY KEY,
      venta_id INTEGER,
      numero_cuota INTEGER NOT NULL,
      cliente_id INTEGER NOT NULL,
      monto REAL NOT NULL,
      total_pagado REAL NOT NULL,
      saldo_pendiente REAL NOT NULL,
      fecha_vencimiento TEXT NOT NULL,
      pagado INTEGER NOT NULL DEFAULT 0,
      esta_vencida INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS pagos_servidor_hoy (
      id INTEGER PRIMARY KEY,
      cuota_id INTEGER NOT NULL,
      cliente_id INTEGER NOT NULL,
      cliente_nombre TEXT NOT NULL,
      monto_pagado REAL NOT NULL,
      metodo_pago TEXT NOT NULL,
      fecha_pago TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS visitas_servidor_hoy (
      id INTEGER PRIMARY KEY,
      ruta_id INTEGER,
      cliente_id INTEGER NOT NULL,
      cliente_nombre TEXT NOT NULL,
      cuota_id INTEGER,
      resultado TEXT NOT NULL,
      resultado_label TEXT NOT NULL,
      fecha_promesa TEXT,
      observaciones TEXT,
      fecha_visita TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS productos (
      id INTEGER PRIMARY KEY,
      nombre TEXT NOT NULL,
      descripcion TEXT NOT NULL,
      categoria TEXT NOT NULL,
      precio_venta REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS inventario (
      bodega_id INTEGER NOT NULL,
      producto_id INTEGER NOT NULL,
      cantidad INTEGER NOT NULL,
      cantidad_minima INTEGER NOT NULL,
      PRIMARY KEY (bodega_id, producto_id)
    );

    CREATE TABLE IF NOT EXISTS zonas (
      id INTEGER PRIMARY KEY,
      nombre TEXT NOT NULL,
      municipio TEXT NOT NULL,
      bodega_id INTEGER NOT NULL,
      bodega_nombre TEXT NOT NULL,
      cobrador_id INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS municipios (
      id INTEGER PRIMARY KEY,
      nombre TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS pagos_locales (
      client_uuid TEXT PRIMARY KEY,
      cuota_id INTEGER NOT NULL,
      cliente_id INTEGER NOT NULL,
      cliente_nombre TEXT NOT NULL,
      monto_pagado REAL NOT NULL,
      metodo_pago TEXT NOT NULL,
      comprobante TEXT NOT NULL DEFAULT '',
      observaciones TEXT NOT NULL DEFAULT '',
      latitud REAL,
      longitud REAL,
      evidencia_base64 TEXT,
      evidencia_nombre TEXT,
      fecha_pago TEXT NOT NULL,
      synced INTEGER NOT NULL DEFAULT 0,
      server_id INTEGER,
      sync_error TEXT
    );

    CREATE TABLE IF NOT EXISTS visitas_locales (
      client_uuid TEXT PRIMARY KEY,
      ruta_id INTEGER,
      cliente_id INTEGER NOT NULL,
      cliente_nombre TEXT NOT NULL,
      cuota_id INTEGER,
      resultado TEXT NOT NULL,
      fecha_promesa TEXT,
      observaciones TEXT NOT NULL DEFAULT '',
      latitud REAL,
      longitud REAL,
      fecha_visita TEXT NOT NULL,
      synced INTEGER NOT NULL DEFAULT 0,
      server_id INTEGER,
      sync_error TEXT
    );

    CREATE TABLE IF NOT EXISTS ventas_locales (
      client_uuid TEXT PRIMARY KEY,
      cliente_id INTEGER NOT NULL,
      cliente_nombre TEXT NOT NULL,
      municipio_id INTEGER NOT NULL,
      zona_id INTEGER NOT NULL,
      descuento REAL NOT NULL DEFAULT 0,
      tipo_venta TEXT NOT NULL DEFAULT 'contado',
      cuota_inicial REAL NOT NULL DEFAULT 0,
      numero_cuotas INTEGER NOT NULL DEFAULT 1,
      periodicidad TEXT NOT NULL DEFAULT 'semanal',
      latitud REAL,
      longitud REAL,
      detalles_json TEXT NOT NULL,
      total_estimado REAL NOT NULL,
      fecha_creacion TEXT NOT NULL,
      synced INTEGER NOT NULL DEFAULT 0,
      server_id INTEGER,
      sync_error TEXT
    );
  `);
}

// --- Sesión ---
export async function saveSession(serverUrl: string, token: string, user: UserInfo): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    `INSERT INTO session_info (id, server_url, token, user_json, last_sync_at, fecha_jornada)
     VALUES (1, ?, ?, ?, NULL, ?)
     ON CONFLICT(id) DO UPDATE SET server_url=excluded.server_url, token=excluded.token, user_json=excluded.user_json`,
    [serverUrl, token, JSON.stringify(user), fechaHoyIso()]
  );
}

export async function getSession(): Promise<SessionInfo | null> {
  const db = await getDb();
  const row = await db.getFirstAsync<{
    server_url: string;
    token: string;
    user_json: string;
    last_sync_at: string | null;
    fecha_jornada: string | null;
  }>('SELECT * FROM session_info WHERE id = 1');
  if (!row) return null;
  return {
    server_url: row.server_url,
    token: row.token,
    user: JSON.parse(row.user_json) as UserInfo,
    last_sync_at: row.last_sync_at,
    fecha_jornada: row.fecha_jornada,
  };
}

export async function clearSession(): Promise<void> {
  const db = await getDb();
  await db.runAsync('DELETE FROM session_info');
}

// --- Guardar descarga (pull) desde servidor ---
export async function savePullData(data: any): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    await db.execAsync(`
      DELETE FROM rutas;
      DELETE FROM clientes;
      DELETE FROM cuotas;
      DELETE FROM pagos_servidor_hoy;
      DELETE FROM visitas_servidor_hoy;
      DELETE FROM productos;
      DELETE FROM inventario;
      DELETE FROM zonas;
      DELETE FROM municipios;
    `);

    for (const r of data.rutas || []) {
      await db.runAsync(
        `INSERT INTO rutas (id, nombre, municipio_id, municipio_nombre, zona_id, zona_nombre, cobrador_id, cobrador_nombre, fecha_programada)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [r.id, r.nombre, r.municipio_id, r.municipio_nombre, r.zona_id, r.zona_nombre || '', r.cobrador_id, r.cobrador_nombre, r.fecha_programada]
      );
    }

    for (const c of data.clientes || []) {
      await db.runAsync(
        `INSERT INTO clientes (id, identificacion, nombre, apellido, codeudor, telefono, direccion, zona_id, zona_nombre, municipio_id, municipio_nombre, lat, lon, saldo_pendiente, en_mora)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [
          c.id, c.identificacion, c.nombre, c.apellido, c.codeudor || '', c.telefono || '',
          c.direccion || '', c.zona_id, c.zona_nombre || '', c.municipio_id, c.municipio_nombre || '',
          c.lat, c.lon, c.saldo_pendiente || 0, c.en_mora ? 1 : 0,
        ]
      );
    }

    for (const q of data.cuotas || []) {
      await db.runAsync(
        `INSERT INTO cuotas (id, venta_id, numero_cuota, cliente_id, monto, total_pagado, saldo_pendiente, fecha_vencimiento, pagado, esta_vencida)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [
          q.id, q.venta_id, q.numero_cuota, q.cliente_id, q.monto, q.total_pagado,
          q.saldo_pendiente, q.fecha_vencimiento, q.pagado ? 1 : 0, q.esta_vencida ? 1 : 0,
        ]
      );
    }

    for (const p of data.pagos_hoy || []) {
      await db.runAsync(
        `INSERT INTO pagos_servidor_hoy (id, cuota_id, cliente_id, cliente_nombre, monto_pagado, metodo_pago, fecha_pago)
         VALUES (?, ?, ?, ?, ?, ?, ?)`,
        [p.id, p.cuota_id, p.cliente_id, p.cliente_nombre, p.monto_pagado, p.metodo_pago, p.fecha_pago]
      );
    }

    for (const v of data.visitas_hoy || []) {
      await db.runAsync(
        `INSERT INTO visitas_servidor_hoy (id, ruta_id, cliente_id, cliente_nombre, cuota_id, resultado, resultado_label, fecha_promesa, observaciones, fecha_visita)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [v.id, v.ruta_id, v.cliente_id, v.cliente_nombre, v.cuota_id, v.resultado, v.resultado_label, v.fecha_promesa, v.observaciones || '', v.fecha_visita]
      );
    }

    for (const prod of data.productos || []) {
      await db.runAsync(
        `INSERT INTO productos (id, nombre, descripcion, categoria, precio_venta) VALUES (?, ?, ?, ?, ?)`,
        [prod.id, prod.nombre, prod.descripcion || '', prod.categoria || '', prod.precio_venta]
      );
    }

    for (const inv of data.inventario || []) {
      await db.runAsync(
        `INSERT INTO inventario (bodega_id, producto_id, cantidad, cantidad_minima) VALUES (?, ?, ?, ?)`,
        [inv.bodega_id, inv.producto_id, inv.cantidad, inv.cantidad_minima]
      );
    }

    for (const z of data.zonas || []) {
      await db.runAsync(
        `INSERT INTO zonas (id, nombre, municipio, bodega_id, bodega_nombre, cobrador_id) VALUES (?, ?, ?, ?, ?, ?)`,
        [z.id, z.nombre, z.municipio, z.bodega_id, z.bodega_nombre, z.cobrador_id]
      );
    }

    for (const m of data.municipios || []) {
      await db.runAsync(`INSERT INTO municipios (id, nombre) VALUES (?, ?)`, [m.id, m.nombre]);
    }

    await db.runAsync(
      `UPDATE session_info SET last_sync_at = ?, fecha_jornada = ? WHERE id = 1`,
      [data.server_timestamp || new Date().toISOString(), data.fecha_jornada || fechaHoyIso()]
    );
  });
}

// --- Operaciones Offline Locales en SQLite ---
export async function registrarPagoLocal(pago: Omit<PagoLocal, 'synced' | 'server_id' | 'sync_error'>): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    const cuota = await db.getFirstAsync<CuotaLocal>('SELECT * FROM cuotas WHERE id = ?', [pago.cuota_id]);
    if (!cuota) throw new Error('Cuota no encontrada en la base local.');
    if (pago.monto_pagado <= 0) throw new Error('El monto debe ser mayor que cero.');
    if (pago.monto_pagado > cuota.saldo_pendiente + 0.01) {
      throw new Error(`El monto excede el saldo pendiente ($${cuota.saldo_pendiente.toFixed(2)}).`);
    }

    await db.runAsync(
      `INSERT INTO pagos_locales (client_uuid, cuota_id, cliente_id, cliente_nombre, monto_pagado, metodo_pago, comprobante, observaciones, latitud, longitud, evidencia_base64, evidencia_nombre, fecha_pago, synced)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)`,
      [
        pago.client_uuid, pago.cuota_id, pago.cliente_id, pago.cliente_nombre, pago.monto_pagado,
        pago.metodo_pago, pago.comprobante, pago.observaciones, pago.latitud, pago.longitud,
        pago.evidencia_base64, pago.evidencia_nombre, pago.fecha_pago,
      ]
    );

    const nuevoPagado = Number((cuota.total_pagado + pago.monto_pagado).toFixed(2));
    const nuevoSaldo = Math.max(0, Number((cuota.monto - nuevoPagado).toFixed(2)));
    const estaPagada = nuevoSaldo <= 0.009 ? 1 : 0;

    await db.runAsync(
      `UPDATE cuotas SET total_pagado = ?, saldo_pendiente = ?, pagado = ? WHERE id = ?`,
      [nuevoPagado, nuevoSaldo, estaPagada, pago.cuota_id]
    );
  });
}

export async function registrarVisitaLocal(visita: Omit<VisitaLocal, 'synced' | 'server_id' | 'sync_error'>): Promise<void> {
  const db = await getDb();
  await db.runAsync(
    `INSERT INTO visitas_locales (client_uuid, ruta_id, cliente_id, cliente_nombre, cuota_id, resultado, fecha_promesa, observaciones, latitud, longitud, fecha_visita, synced)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)`,
    [
      visita.client_uuid, visita.ruta_id, visita.cliente_id, visita.cliente_nombre, visita.cuota_id,
      visita.resultado, visita.fecha_promesa, visita.observaciones, visita.latitud, visita.longitud,
      visita.fecha_visita,
    ]
  );
}

export async function registrarVentaLocal(
  venta: Omit<VentaLocal, 'synced' | 'server_id' | 'sync_error'>,
  bodegaId: number
): Promise<void> {
  const db = await getDb();
  const detalles: VentaDetalleItem[] = JSON.parse(venta.detalles_json);
  if (!detalles.length) throw new Error('Agrega al menos un producto.');

  await db.withTransactionAsync(async () => {
    for (const d of detalles) {
      const inv = await db.getFirstAsync<InventarioLocal>(
        'SELECT * FROM inventario WHERE bodega_id = ? AND producto_id = ?',
        [bodegaId, d.producto_id]
      );
      if (!inv || inv.cantidad < d.cantidad) {
        throw new Error(`Stock insuficiente para ${d.nombre}. Disponible: ${inv ? inv.cantidad : 0}.`);
      }
    }

    for (const d of detalles) {
      await db.runAsync(
        'UPDATE inventario SET cantidad = cantidad - ? WHERE bodega_id = ? AND producto_id = ?',
        [d.cantidad, bodegaId, d.producto_id]
      );
    }

    await db.runAsync(
      `INSERT INTO ventas_locales (client_uuid, cliente_id, cliente_nombre, municipio_id, zona_id, descuento, tipo_venta, cuota_inicial, numero_cuotas, periodicidad, latitud, longitud, detalles_json, total_estimado, fecha_creacion, synced)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)`,
      [
        venta.client_uuid, venta.cliente_id, venta.cliente_nombre, venta.municipio_id, venta.zona_id,
        venta.descuento, venta.tipo_venta, venta.cuota_inicial, venta.numero_cuotas, venta.periodicidad,
        venta.latitud, venta.longitud, venta.detalles_json, venta.total_estimado, venta.fecha_creacion,
      ]
    );
  });
}

// --- Consultas locales ---
export async function getRutas(): Promise<RutaLocal[]> {
  const db = await getDb();
  return db.getAllAsync<RutaLocal>('SELECT * FROM rutas ORDER BY fecha_programada DESC');
}

export async function getClientes(): Promise<ClienteLocal[]> {
  const db = await getDb();
  return db.getAllAsync<ClienteLocal>('SELECT * FROM clientes ORDER BY nombre, apellido');
}

export async function getProductos(): Promise<ProductoLocal[]> {
  const db = await getDb();
  return db.getAllAsync<ProductoLocal>('SELECT * FROM productos ORDER BY nombre');
}

export async function getZonas(): Promise<ZonaLocal[]> {
  const db = await getDb();
  return db.getAllAsync<ZonaLocal>('SELECT * FROM zonas ORDER BY nombre');
}

export async function getMunicipios(): Promise<MunicipioLocal[]> {
  const db = await getDb();
  return db.getAllAsync<MunicipioLocal>('SELECT * FROM municipios ORDER BY nombre');
}

export async function getStockProducto(bodegaId: number, productoId: number): Promise<number> {
  const db = await getDb();
  const inv = await db.getFirstAsync<InventarioLocal>(
    'SELECT * FROM inventario WHERE bodega_id = ? AND producto_id = ?',
    [bodegaId, productoId]
  );
  return inv ? inv.cantidad : 0;
}

export async function getParadasDinamicasRuta(
  ruta: RutaLocal | null,
  origin: { lat: number; lon: number } | null
): Promise<{
  paradasPendientes: ParadaRuta[];
  gestionadosHoy: ClienteGestionadoHoy[];
  totalSaldoPendiente: number;
}> {
  const db = await getDb();
  const hoy = fechaHoyIso();

  const clientes = await db.getAllAsync<ClienteLocal>('SELECT * FROM clientes');
  const clientesMap = new Map<number, ClienteLocal>();
  for (const c of clientes) clientesMap.set(c.id, c);

  // Clientes ya gestionados hoy (locales no sincronizados + descargados del servidor hoy)
  const gestionadosMap = new Map<number, ClienteGestionadoHoy>();

  const pagosSrv = await db.getAllAsync<{ cliente_id: number; monto_pagado: number }>(
    'SELECT cliente_id, monto_pagado FROM pagos_servidor_hoy'
  );
  for (const p of pagosSrv) {
    const cli = clientesMap.get(p.cliente_id);
    if (cli) {
      gestionadosMap.set(cli.id, {
        cliente: cli,
        tipo: 'pago',
        etiqueta: `Pago sincronizado ($${p.monto_pagado.toFixed(0)})`,
      });
    }
  }

  const pagosLoc = await db.getAllAsync<PagoLocal>(
    `SELECT * FROM pagos_locales WHERE substr(fecha_pago, 1, 10) = ?`,
    [hoy]
  );
  for (const p of pagosLoc) {
    const cli = clientesMap.get(p.cliente_id);
    if (cli) {
      gestionadosMap.set(cli.id, {
        cliente: cli,
        tipo: 'pago',
        etiqueta: `Pago local ($${p.monto_pagado.toFixed(0)})${p.synced ? '' : ' · Por enviar'}`,
      });
    }
  }

  const visitasSrv = await db.getAllAsync<{ cliente_id: number; resultado_label: string }>(
    'SELECT cliente_id, resultado_label FROM visitas_servidor_hoy'
  );
  for (const v of visitasSrv) {
    const cli = clientesMap.get(v.cliente_id);
    if (cli && !gestionadosMap.has(cli.id)) {
      gestionadosMap.set(cli.id, { cliente: cli, tipo: 'visita', etiqueta: v.resultado_label });
    }
  }

  const visitasLoc = await db.getAllAsync<VisitaLocal>(
    `SELECT * FROM visitas_locales WHERE substr(fecha_visita, 1, 10) = ?`,
    [hoy]
  );
  for (const v of visitasLoc) {
    const cli = clientesMap.get(v.cliente_id);
    if (cli && !gestionadosMap.has(cli.id)) {
      gestionadosMap.set(cli.id, {
        cliente: cli,
        tipo: 'visita',
        etiqueta: `${v.resultado.replace('_', ' ')}${v.synced ? '' : ' · Por enviar'}`,
      });
    }
  }

  const cuotas = await db.getAllAsync<CuotaLocal>(
    'SELECT * FROM cuotas WHERE pagado = 0 ORDER BY fecha_vencimiento ASC, numero_cuota ASC'
  );

  // Filtrar por zona/municipio de la ruta seleccionada (si hay ruta)
  const grupos = new Map<number, { cliente: ClienteLocal; cuotas: CuotaLocal[]; saldoTotal: number; tieneVencida: boolean }>();
  let totalSaldoPendiente = 0;

  for (const q of cuotas) {
    const cli = clientesMap.get(q.cliente_id);
    if (!cli) continue;
    if (ruta) {
      if (ruta.zona_id && cli.zona_id !== ruta.zona_id) continue;
      if (!ruta.zona_id && cli.municipio_id !== ruta.municipio_id) continue;
    }
    totalSaldoPendiente += q.saldo_pendiente;

    // Excluir del recorrido activo a clientes ya gestionados hoy
    if (gestionadosMap.has(cli.id)) continue;

    if (!grupos.has(cli.id)) {
      grupos.set(cli.id, { cliente: cli, cuotas: [], saldoTotal: 0, tieneVencida: false });
    }
    const g = grupos.get(cli.id)!;
    g.cuotas.push(q);
    g.saldoTotal += q.saldo_pendiente;
    if (q.esta_vencida === 1) g.tieneVencida = true;
  }

  // Ordenar con Vecino más cercano si hay GPS
  const conGps = Array.from(grupos.values()).filter((g) => g.cliente.lat !== null && g.cliente.lon !== null);
  const sinGps = Array.from(grupos.values()).filter((g) => g.cliente.lat === null || g.cliente.lon === null);

  const ordenadas: ParadaRuta[] = [];
  const restantes = [...conGps];
  let refLat = origin ? origin.lat : restantes[0]?.cliente.lat ?? 0;
  let refLon = origin ? origin.lon : restantes[0]?.cliente.lon ?? 0;
  let hayOrigen = Boolean(origin);

  while (restantes.length > 0) {
    let bestIdx = 0;
    let bestDist = Infinity;
    for (let i = 0; i < restantes.length; i++) {
      const d = distanciaHaversineKm(refLat, refLon, restantes[i].cliente.lat!, restantes[i].cliente.lon!);
      if (d < bestDist) {
        bestDist = d;
        bestIdx = i;
      }
    }
    const picked = restantes.splice(bestIdx, 1)[0];
    ordenadas.push({
      orden: ordenadas.length + 1,
      cliente: picked.cliente,
      cuotaPrincipal: picked.cuotas[0],
      cuotas: picked.cuotas,
      saldoTotal: picked.saldoTotal,
      tieneVencida: picked.tieneVencida,
      distanciaKm: hayOrigen || ordenadas.length > 0 ? Number(bestDist.toFixed(2)) : 0,
    });
    refLat = picked.cliente.lat!;
    refLon = picked.cliente.lon!;
    hayOrigen = true;
  }

  for (const sg of sinGps) {
    ordenadas.push({
      orden: ordenadas.length + 1,
      cliente: sg.cliente,
      cuotaPrincipal: sg.cuotas[0],
      cuotas: sg.cuotas,
      saldoTotal: sg.saldoTotal,
      tieneVencida: sg.tieneVencida,
      distanciaKm: 0,
    });
  }

  return {
    paradasPendientes: ordenadas,
    gestionadosHoy: Array.from(gestionadosMap.values()),
    totalSaldoPendiente,
  };
}

export async function getResumenCajaHoy(): Promise<{ efectivo: number; digital: number; total: number; cantidad: number }> {
  const db = await getDb();
  const hoy = fechaHoyIso();
  const srv = await db.getAllAsync<{ monto_pagado: number; metodo_pago: string }>(
    'SELECT monto_pagado, metodo_pago FROM pagos_servidor_hoy'
  );
  const loc = await db.getAllAsync<{ monto_pagado: number; metodo_pago: string }>(
    `SELECT monto_pagado, metodo_pago FROM pagos_locales WHERE synced = 0 AND substr(fecha_pago, 1, 10) = ?`,
    [hoy]
  );

  let efectivo = 0;
  let digital = 0;
  for (const p of [...srv, ...loc]) {
    if (p.metodo_pago === 'efectivo') efectivo += p.monto_pagado;
    else digital += p.monto_pagado;
  }
  return {
    efectivo,
    digital,
    total: efectivo + digital,
    cantidad: srv.length + loc.length,
  };
}

export async function getPendientesSync(): Promise<{
  pagos: PagoLocal[];
  visitas: VisitaLocal[];
  ventas: VentaLocal[];
}> {
  const db = await getDb();
  const pagos = await db.getAllAsync<PagoLocal>('SELECT * FROM pagos_locales WHERE synced = 0 ORDER BY fecha_pago ASC');
  const visitas = await db.getAllAsync<VisitaLocal>('SELECT * FROM visitas_locales WHERE synced = 0 ORDER BY fecha_visita ASC');
  const ventas = await db.getAllAsync<VentaLocal>('SELECT * FROM ventas_locales WHERE synced = 0 ORDER BY fecha_creacion ASC');
  return { pagos, visitas, ventas };
}

export async function getVentasLocalesRecientes(): Promise<VentaLocal[]> {
  const db = await getDb();
  return db.getAllAsync<VentaLocal>('SELECT * FROM ventas_locales ORDER BY fecha_creacion DESC LIMIT 30');
}

export async function marcarRegistroSync(
  tabla: 'pagos_locales' | 'visitas_locales' | 'ventas_locales',
  clientUuid: string,
  serverId: number | null,
  errorMsg: string | null
): Promise<void> {
  const db = await getDb();
  if (errorMsg) {
    await db.runAsync(`UPDATE ${tabla} SET sync_error = ? WHERE client_uuid = ?`, [errorMsg, clientUuid]);
  } else {
    await db.runAsync(`UPDATE ${tabla} SET synced = 1, server_id = ?, sync_error = NULL WHERE client_uuid = ?`, [
      serverId,
      clientUuid,
    ]);
  }
}

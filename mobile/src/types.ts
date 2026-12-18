export type UserRole = 'admin' | 'vendedor' | 'cobrador';

export interface EmpleadoInfo {
  id: number;
  identificacion: string;
  nombre: string;
  apellido: string;
  tipo: 'vendedor' | 'cobrador';
  activo: boolean;
}

export interface UserInfo {
  id: number;
  username: string;
  role: UserRole;
  empleado: EmpleadoInfo | null;
}

export interface SessionInfo {
  server_url: string;
  token: string;
  user: UserInfo;
  last_sync_at: string | null;
  fecha_jornada: string | null;
}

export interface RutaLocal {
  id: number;
  nombre: string;
  municipio_id: number;
  municipio_nombre: string;
  zona_id: number | null;
  zona_nombre: string;
  cobrador_id: number;
  cobrador_nombre: string;
  fecha_programada: string;
}

export interface ClienteLocal {
  id: number;
  identificacion: string;
  nombre: string;
  apellido: string;
  codeudor: string;
  telefono: string;
  direccion: string;
  zona_id: number | null;
  zona_nombre: string;
  municipio_id: number | null;
  municipio_nombre: string;
  lat: number | null;
  lon: number | null;
  saldo_pendiente: number;
  en_mora: number; // 0 | 1 in SQLite
}

export interface CuotaLocal {
  id: number;
  venta_id: number | null;
  numero_cuota: number;
  cliente_id: number;
  monto: number;
  total_pagado: number;
  saldo_pendiente: number;
  fecha_vencimiento: string;
  pagado: number; // 0 | 1
  esta_vencida: number; // 0 | 1
}

export interface ProductoLocal {
  id: number;
  nombre: string;
  descripcion: string;
  categoria: string;
  precio_venta: number;
}

export interface InventarioLocal {
  bodega_id: number;
  producto_id: number;
  cantidad: number;
  cantidad_minima: number;
}

export interface ZonaLocal {
  id: number;
  nombre: string;
  municipio: string;
  bodega_id: number;
  bodega_nombre: string;
  cobrador_id: number;
}

export interface MunicipioLocal {
  id: number;
  nombre: string;
}

export interface PagoLocal {
  client_uuid: string;
  cuota_id: number;
  cliente_id: number;
  cliente_nombre: string;
  monto_pagado: number;
  metodo_pago: 'efectivo' | 'transferencia' | 'nequi' | 'otro';
  comprobante: string;
  observaciones: string;
  latitud: number | null;
  longitud: number | null;
  evidencia_base64: string | null;
  evidencia_nombre: string | null;
  fecha_pago: string;
  synced: number; // 0 | 1
  server_id: number | null;
  sync_error: string | null;
}

export interface VisitaLocal {
  client_uuid: string;
  ruta_id: number | null;
  cliente_id: number;
  cliente_nombre: string;
  cuota_id: number | null;
  resultado: 'no_estaba' | 'promesa_pago' | 'reprogramado' | 'sin_dinero' | 'otro';
  fecha_promesa: string | null;
  observaciones: string;
  latitud: number | null;
  longitud: number | null;
  fecha_visita: string;
  synced: number;
  server_id: number | null;
  sync_error: string | null;
}

export interface VentaDetalleItem {
  producto_id: number;
  nombre: string;
  cantidad: number;
  precio_unitario: number;
}

export interface VentaLocal {
  client_uuid: string;
  cliente_id: number;
  cliente_nombre: string;
  municipio_id: number;
  zona_id: number;
  descuento: number;
  tipo_venta: 'contado' | 'credito';
  cuota_inicial: number;
  numero_cuotas: number;
  periodicidad: 'diaria' | 'semanal' | 'quincenal' | 'mensual';
  latitud: number | null;
  longitud: number | null;
  detalles_json: string;
  total_estimado: number;
  fecha_creacion: string;
  synced: number;
  server_id: number | null;
  sync_error: string | null;
}

export interface ParadaRuta {
  orden: number;
  cliente: ClienteLocal;
  cuotaPrincipal: CuotaLocal;
  cuotas: CuotaLocal[];
  saldoTotal: number;
  tieneVencida: boolean;
  distanciaKm: number;
}

export interface ClienteGestionadoHoy {
  cliente: ClienteLocal;
  tipo: 'pago' | 'visita';
  etiqueta: string;
}

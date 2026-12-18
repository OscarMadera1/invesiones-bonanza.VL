import * as ImagePicker from 'expo-image-picker';
import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Modal,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import {
  getParadasDinamicasRuta,
  getResumenCajaHoy,
  getRutas,
  registrarPagoLocal,
  registrarVisitaLocal,
} from '../db/database';
import { ClienteGestionadoHoy, ParadaRuta, RutaLocal } from '../types';
import {
  abrirGoogleMapsParada,
  abrirGoogleMapsRuta,
  abrirWhatsApp,
  fechaHoyIso,
  formatearPesos,
  generarUuid,
  obtenerGpsActual,
} from '../utils/helpers';

interface Props {
  refreshKey: number;
  onDataChanged: () => void;
}

const METODOS: Array<{ key: 'efectivo' | 'nequi' | 'transferencia' | 'otro'; label: string }> = [
  { key: 'efectivo', label: 'Efectivo' },
  { key: 'nequi', label: 'Nequi/Davi' },
  { key: 'transferencia', label: 'Transf.' },
  { key: 'otro', label: 'Otro' },
];

const RESULTADOS_VISITA: Array<{
  key: 'promesa_pago' | 'no_estaba' | 'reprogramado' | 'sin_dinero' | 'otro';
  label: string;
}> = [
  { key: 'promesa_pago', label: 'Promesa de pago' },
  { key: 'no_estaba', label: 'No se encontraba' },
  { key: 'reprogramado', label: 'Reprogramado' },
  { key: 'sin_dinero', label: 'Sin dinero' },
  { key: 'otro', label: 'Otro' },
];

export default function RutaCobroScreen({ refreshKey, onDataChanged }: Props) {
  const [rutas, setRutas] = useState<RutaLocal[]>([]);
  const [rutaActiva, setRutaActiva] = useState<RutaLocal | null>(null);
  const [originGps, setOriginGps] = useState<{ lat: number; lon: number } | null>(null);
  const [paradas, setParadas] = useState<ParadaRuta[]>([]);
  const [gestionados, setGestionados] = useState<ClienteGestionadoHoy[]>([]);
  const [totalSaldo, setTotalSaldo] = useState(0);
  const [resumenHoy, setResumenHoy] = useState({ efectivo: 0, digital: 0, total: 0, cantidad: 0 });
  const [mostrarGestionados, setMostrarGestionados] = useState(false);

  // Modal de Pago
  const [paradaPago, setParadaPago] = useState<ParadaRuta | null>(null);
  const [montoPago, setMontoPago] = useState('');
  const [metodoPago, setMetodoPago] = useState<'efectivo' | 'nequi' | 'transferencia' | 'otro'>('efectivo');
  const [comprobante, setComprobante] = useState('');
  const [observacionesPago, setObservacionesPago] = useState('');
  const [evidenciaB64, setEvidenciaB64] = useState<string | null>(null);
  const [evidenciaNombre, setEvidenciaNombre] = useState<string | null>(null);

  // Modal de Visita / Promesa
  const [paradaVisita, setParadaVisita] = useState<ParadaRuta | null>(null);
  const [resultadoVisita, setResultadoVisita] = useState<
    'promesa_pago' | 'no_estaba' | 'reprogramado' | 'sin_dinero' | 'otro'
  >('promesa_pago');
  const [fechaPromesa, setFechaPromesa] = useState(fechaHoyIso());
  const [obsVisita, setObsVisita] = useState('');

  const cargarDatos = useCallback(async () => {
    const listaRutas = await getRutas();
    setRutas(listaRutas);
    const seleccionada =
      (rutaActiva && listaRutas.find((r) => r.id === rutaActiva.id)) || listaRutas[0] || null;
    setRutaActiva(seleccionada);

    const { paradasPendientes, gestionadosHoy, totalSaldoPendiente } = await getParadasDinamicasRuta(
      seleccionada,
      originGps
    );
    setParadas(paradasPendientes);
    setGestionados(gestionadosHoy);
    setTotalSaldo(totalSaldoPendiente);
    setResumenHoy(await getResumenCajaHoy());
  }, [rutaActiva, originGps]);

  useEffect(() => {
    cargarDatos();
  }, [refreshKey, originGps, rutaActiva?.id]);

  const optimizarDesdeGps = async () => {
    const gps = await obtenerGpsActual();
    if (!gps) {
      Alert.alert('GPS no disponible', 'Activa los permisos de ubicación en tu teléfono.');
      return;
    }
    setOriginGps(gps);
    Alert.alert('Ruta optimizada', 'Las paradas pendientes se ordenaron desde tu ubicación actual.');
  };

  const abrirModalPago = (parada: ParadaRuta) => {
    setParadaPago(parada);
    setMontoPago(parada.cuotaPrincipal.saldo_pendiente.toFixed(2));
    setMetodoPago('efectivo');
    setComprobante('');
    setObservacionesPago('');
    setEvidenciaB64(null);
    setEvidenciaNombre(null);
  };

  const seleccionarEvidencia = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      Alert.alert('Permiso requerido', 'Habilita acceso a galería para adjuntar el comprobante.');
      return;
    }
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      quality: 0.6,
      base64: true,
    });
    if (!res.canceled && res.assets?.[0]?.base64) {
      setEvidenciaB64(res.assets[0].base64);
      setEvidenciaNombre(`comprobante_${Date.now()}.jpg`);
    }
  };

  const guardarPagoOffline = async () => {
    if (!paradaPago) return;
    const montoNum = parseFloat(montoPago);
    if (isNaN(montoNum) || montoNum <= 0) {
      Alert.alert('Monto inválido', 'Ingresa un valor mayor a cero.');
      return;
    }

    try {
      const gps = await obtenerGpsActual();
      await registrarPagoLocal({
        client_uuid: generarUuid(),
        cuota_id: paradaPago.cuotaPrincipal.id,
        cliente_id: paradaPago.cliente.id,
        cliente_nombre: `${paradaPago.cliente.nombre} ${paradaPago.cliente.apellido}`,
        monto_pagado: montoNum,
        metodo_pago: metodoPago,
        comprobante: comprobante.trim(),
        observaciones: observacionesPago.trim(),
        latitud: gps?.lat ?? null,
        longitud: gps?.lon ?? null,
        evidencia_base64: evidenciaB64,
        evidencia_nombre: evidenciaNombre,
        fecha_pago: new Date().toISOString(),
      });

      const cliente = paradaPago.cliente;
      const saldoRestante = Math.max(0, paradaPago.cuotaPrincipal.saldo_pendiente - montoNum);
      setParadaPago(null);
      await cargarDatos();
      onDataChanged();

      Alert.alert(
        'Pago guardado en SQLite',
        'El cobro se registró localmente y la ruta se actualizó. ¿Deseas enviar el comprobante por WhatsApp?',
        [
          { text: 'Cerrar', style: 'cancel' },
          {
            text: 'Enviar WhatsApp',
            onPress: () => {
              const msg = `Hola ${cliente.nombre}, gracias por tu pago en *Inversiones Bonanza*.\n*Valor pagado:* ${formatearPesos(montoNum)} (${metodoPago})\n*Saldo restante cuota:* ${formatearPesos(saldoRestante)}`;
              abrirWhatsApp(cliente.telefono, msg);
            },
          },
        ]
      );
    } catch (err: any) {
      Alert.alert('Error', err?.message || 'No se pudo guardar el pago.');
    }
  };

  const abrirModalVisita = (parada: ParadaRuta) => {
    setParadaVisita(parada);
    setResultadoVisita('promesa_pago');
    setFechaPromesa(fechaHoyIso());
    setObsVisita('');
  };

  const guardarVisitaOffline = async () => {
    if (!paradaVisita) return;
    if (resultadoVisita === 'promesa_pago' && !/^\d{4}-\d{2}-\d{2}$/.test(fechaPromesa.trim())) {
      Alert.alert('Fecha requerida', 'Ingresa la fecha de promesa en formato AAAA-MM-DD.');
      return;
    }

    try {
      const gps = await obtenerGpsActual();
      await registrarVisitaLocal({
        client_uuid: generarUuid(),
        ruta_id: rutaActiva?.id ?? null,
        cliente_id: paradaVisita.cliente.id,
        cliente_nombre: `${paradaVisita.cliente.nombre} ${paradaVisita.cliente.apellido}`,
        cuota_id: paradaVisita.cuotaPrincipal.id,
        resultado: resultadoVisita,
        fecha_promesa: resultadoVisita === 'promesa_pago' ? fechaPromesa.trim() : null,
        observaciones: obsVisita.trim(),
        latitud: gps?.lat ?? null,
        longitud: gps?.lon ?? null,
        fecha_visita: new Date().toISOString(),
      });

      setParadaVisita(null);
      await cargarDatos();
      onDataChanged();
      Alert.alert('Novedad guardada', 'El cliente salió del recorrido pendiente de hoy.');
    } catch (err: any) {
      Alert.alert('Error', err?.message || 'No se pudo registrar la visita.');
    }
  };

  const totalClientes = paradas.length + gestionados.length;
  const progresoPct = totalClientes > 0 ? Math.round((gestionados.length / totalClientes) * 100) : 0;

  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.scroll}>
        {/* Selector de Rutas */}
        {rutas.length > 0 && (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chipsRow}>
            {rutas.map((r) => (
              <TouchableOpacity
                key={r.id}
                style={[styles.chip, rutaActiva?.id === r.id && styles.chipActive]}
                onPress={() => setRutaActiva(r)}
              >
                <Text style={[styles.chipText, rutaActiva?.id === r.id && styles.chipTextActive]}>
                  {r.nombre}
                </Text>
              </TouchableOpacity>
            ))}
          </ScrollView>
        )}

        {/* Tarjeta resumen de jornada */}
        <View style={styles.summaryCard}>
          <View style={styles.summaryRow}>
            <View style={styles.summaryCol}>
              <Text style={styles.summaryLabel}>PENDIENTES</Text>
              <Text style={styles.summaryValue}>{paradas.length}</Text>
              <Text style={styles.summaryHint}>
                {gestionados.length}/{totalClientes} ({progresoPct}%)
              </Text>
            </View>
            <View style={styles.summaryCol}>
              <Text style={styles.summaryLabel}>SALDO RUTA</Text>
              <Text style={[styles.summaryValue, { color: '#e67e22' }]}>{formatearPesos(totalSaldo)}</Text>
            </View>
            <View style={styles.summaryCol}>
              <Text style={styles.summaryLabel}>RECAUDO HOY</Text>
              <Text style={[styles.summaryValue, { color: '#27ae60' }]}>{formatearPesos(resumenHoy.total)}</Text>
              <Text style={styles.summaryHint}>Ef: {formatearPesos(resumenHoy.efectivo)}</Text>
            </View>
          </View>

          <View style={styles.progressTrack}>
            <View style={[styles.progressFill, { width: `${progresoPct}%` }]} />
          </View>

          <View style={styles.actionsBar}>
            <TouchableOpacity style={styles.btnOutline} onPress={optimizarDesdeGps}>
              <Text style={styles.btnOutlineText}>📍 Optimizar GPS</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.btnGreen}
              onPress={async () => {
                const ok = await abrirGoogleMapsRuta(paradas, originGps);
                if (!ok) Alert.alert('Sin GPS', 'No hay paradas pendientes con coordenadas GPS.');
              }}
            >
              <Text style={styles.btnWhiteText}>🗺️ Google Maps</Text>
            </TouchableOpacity>
          </View>
        </View>

        {/* Toggle gestionados */}
        <View style={styles.toggleRow}>
          <Text style={styles.sectionTitle}>Paradas Pendientes ({paradas.length})</Text>
          <View style={styles.switchWrap}>
            <Text style={styles.switchLabel}>Ver gestionados ({gestionados.length})</Text>
            <Switch value={mostrarGestionados} onValueChange={setMostrarGestionados} />
          </View>
        </View>

        {paradas.length === 0 ? (
          <View style={styles.emptyBox}>
            <Text style={styles.emptyText}>
              {gestionados.length > 0
                ? '✅ ¡Jornada completada! Todos los clientes de esta ruta ya fueron gestionados hoy.'
                : 'No hay cuotas pendientes descargadas. Ve a "Sincronizar" para descargar la ruta del servidor.'}
            </Text>
          </View>
        ) : (
          paradas.map((p) => (
            <View key={p.cliente.id} style={styles.stopCard}>
              <View style={styles.stopHeader}>
                <View style={[styles.orderBadge, p.tieneVencida ? styles.badgeRed : styles.badgeAmber]}>
                  <Text style={styles.orderText}>#{p.orden}</Text>
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={styles.clientName}>
                    {p.cliente.nombre} {p.cliente.apellido}
                  </Text>
                  <Text style={styles.clientSub}>
                    {p.cliente.direccion} · Tel: {p.cliente.telefono}
                  </Text>
                </View>
                <View style={{ alignItems: 'flex-end' }}>
                  <Text style={styles.saldoText}>{formatearPesos(p.saldoTotal)}</Text>
                  <Text style={styles.metaText}>
                    {p.cuotas.length} cuota(s) {p.distanciaKm > 0 ? `· ${p.distanciaKm} km` : ''}
                  </Text>
                </View>
              </View>

              <View style={styles.stopActions}>
                <TouchableOpacity style={styles.btnCobrar} onPress={() => abrirModalPago(p)}>
                  <Text style={styles.btnWhiteText}>💵 Cobrar</Text>
                </TouchableOpacity>
                <TouchableOpacity style={styles.btnNovedad} onPress={() => abrirModalVisita(p)}>
                  <Text style={styles.btnDarkText}>📝 Promesa/Nov.</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={styles.btnIcon}
                  onPress={() => {
                    const msg = `Hola ${p.cliente.nombre}, te saludamos de *Inversiones Bonanza*. Recordatorio de tu cuota pendiente por ${formatearPesos(p.cuotaPrincipal.saldo_pendiente)}.`;
                    abrirWhatsApp(p.cliente.telefono, msg);
                  }}
                >
                  <Text style={styles.btnIconText}>💬</Text>
                </TouchableOpacity>
                {p.cliente.lat !== null && p.cliente.lon !== null && (
                  <TouchableOpacity
                    style={styles.btnIcon}
                    onPress={() => abrirGoogleMapsParada(p.cliente.lat!, p.cliente.lon!)}
                  >
                    <Text style={styles.btnIconText}>🧭</Text>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          ))
        )}

        {/* Lista opcional de gestionados hoy */}
        {mostrarGestionados && gestionados.length > 0 && (
          <View style={{ marginTop: 14 }}>
            <Text style={styles.sectionTitle}>Gestionados Hoy ({gestionados.length})</Text>
            {gestionados.map((g) => (
              <View key={g.cliente.id} style={styles.doneCard}>
                <Text style={styles.doneName}>
                  ✓ {g.cliente.nombre} {g.cliente.apellido}
                </Text>
                <Text style={styles.doneSub}>{g.etiqueta}</Text>
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      {/* Modal Registrar Pago Offline */}
      <Modal visible={Boolean(paradaPago)} animationType="slide" transparent>
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <Text style={styles.modalTitle}>Registrar Cobro (SQLite)</Text>
            {paradaPago && (
              <Text style={styles.modalSub}>
                {paradaPago.cliente.nombre} {paradaPago.cliente.apellido} · Cuota #
                {paradaPago.cuotaPrincipal.numero_cuota} (Saldo:{' '}
                {formatearPesos(paradaPago.cuotaPrincipal.saldo_pendiente)})
              </Text>
            )}

            <Text style={styles.label}>Monto a pagar ($)</Text>
            <TextInput
              style={styles.input}
              keyboardType="numeric"
              value={montoPago}
              onChangeText={setMontoPago}
            />

            <Text style={styles.label}>Método de pago</Text>
            <View style={styles.methodRow}>
              {METODOS.map((m) => (
                <TouchableOpacity
                  key={m.key}
                  style={[styles.methodChip, metodoPago === m.key && styles.methodChipActive]}
                  onPress={() => setMetodoPago(m.key)}
                >
                  <Text style={[styles.methodText, metodoPago === m.key && styles.methodTextActive]}>
                    {m.label}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>

            <Text style={styles.label}>N° Comprobante (opcional)</Text>
            <TextInput
              style={styles.input}
              value={comprobante}
              onChangeText={setComprobante}
              placeholder="Ej. NEQ-12345"
            />

            <TouchableOpacity style={styles.btnAttach} onPress={seleccionarEvidencia}>
              <Text style={styles.btnOutlineText}>
                {evidenciaNombre ? `📎 Adjunto: ${evidenciaNombre}` : '📎 Adjuntar foto de comprobante'}
              </Text>
            </TouchableOpacity>

            <Text style={styles.label}>Observaciones</Text>
            <TextInput
              style={styles.input}
              value={observacionesPago}
              onChangeText={setObservacionesPago}
              placeholder="Opcional"
            />

            <View style={styles.modalActions}>
              <TouchableOpacity style={styles.btnCancel} onPress={() => setParadaPago(null)}>
                <Text style={styles.btnDarkText}>Cancelar</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.btnSave} onPress={guardarPagoOffline}>
                <Text style={styles.btnWhiteText}>Guardar Cobro</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>

      {/* Modal Registrar Visita / Promesa */}
      <Modal visible={Boolean(paradaVisita)} animationType="slide" transparent>
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <Text style={styles.modalTitle}>Registrar Visita / Promesa</Text>
            {paradaVisita && (
              <Text style={styles.modalSub}>
                {paradaVisita.cliente.nombre} {paradaVisita.cliente.apellido}
              </Text>
            )}

            <Text style={styles.label}>Resultado de la visita</Text>
            <View style={styles.methodRow}>
              {RESULTADOS_VISITA.map((r) => (
                <TouchableOpacity
                  key={r.key}
                  style={[styles.methodChip, resultadoVisita === r.key && styles.methodChipActive]}
                  onPress={() => setResultadoVisita(r.key)}
                >
                  <Text style={[styles.methodText, resultadoVisita === r.key && styles.methodTextActive]}>
                    {r.label}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>

            {resultadoVisita === 'promesa_pago' && (
              <>
                <Text style={styles.label}>Fecha de promesa (AAAA-MM-DD)</Text>
                <TextInput
                  style={styles.input}
                  value={fechaPromesa}
                  onChangeText={setFechaPromesa}
                  placeholder="2026-12-20"
                />
              </>
            )}

            <Text style={styles.label}>Observaciones</Text>
            <TextInput
              style={styles.input}
              value={obsVisita}
              onChangeText={setObsVisita}
              placeholder="Ej. Pasa mañana a las 3pm"
            />

            <View style={styles.modalActions}>
              <TouchableOpacity style={styles.btnCancel} onPress={() => setParadaVisita(null)}>
                <Text style={styles.btnDarkText}>Cancelar</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.btnSave} onPress={guardarVisitaOffline}>
                <Text style={styles.btnWhiteText}>Guardar Novedad</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f0f2f5' },
  scroll: { padding: 14, paddingBottom: 30 },
  chipsRow: { marginBottom: 10 },
  chip: {
    backgroundColor: '#fff',
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 8,
    marginRight: 8,
    borderWidth: 1,
    borderColor: '#dcdde1',
  },
  chipActive: { backgroundColor: '#2c3e50', borderColor: '#2c3e50' },
  chipText: { color: '#2c3e50', fontWeight: '600' },
  chipTextActive: { color: '#fff' },
  summaryCard: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 14,
    marginBottom: 14,
    elevation: 2,
  },
  summaryRow: { flexDirection: 'row', justifyContent: 'space-between' },
  summaryCol: { flex: 1, alignItems: 'center' },
  summaryLabel: { fontSize: 10, color: '#7f8c8d', fontWeight: '700' },
  summaryValue: { fontSize: 18, fontWeight: '800', color: '#2c3e50', marginTop: 2 },
  summaryHint: { fontSize: 11, color: '#7f8c8d' },
  progressTrack: {
    height: 7,
    backgroundColor: '#ecf0f1',
    borderRadius: 4,
    marginTop: 10,
    overflow: 'hidden',
  },
  progressFill: { height: '100%', backgroundColor: '#27ae60' },
  actionsBar: { flexDirection: 'row', gap: 10, marginTop: 12 },
  btnOutline: {
    flex: 1,
    borderWidth: 1,
    borderColor: '#3498db',
    borderRadius: 8,
    paddingVertical: 9,
    alignItems: 'center',
  },
  btnOutlineText: { color: '#2980b9', fontWeight: '700', fontSize: 13 },
  btnGreen: {
    flex: 1,
    backgroundColor: '#27ae60',
    borderRadius: 8,
    paddingVertical: 9,
    alignItems: 'center',
  },
  btnWhiteText: { color: '#fff', fontWeight: '700', fontSize: 13 },
  btnDarkText: { color: '#2c3e50', fontWeight: '700', fontSize: 13 },
  toggleRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: '#2c3e50' },
  switchWrap: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  switchLabel: { fontSize: 12, color: '#555' },
  emptyBox: { backgroundColor: '#fff', padding: 18, borderRadius: 12 },
  emptyText: { color: '#2c3e50', textAlign: 'center', fontSize: 14 },
  stopCard: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 12,
    marginBottom: 10,
    elevation: 2,
  },
  stopHeader: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  orderBadge: {
    width: 34,
    height: 34,
    borderRadius: 17,
    justifyContent: 'center',
    alignItems: 'center',
  },
  badgeRed: { backgroundColor: '#e74c3c' },
  badgeAmber: { backgroundColor: '#f39c12' },
  orderText: { color: '#fff', fontWeight: '800', fontSize: 13 },
  clientName: { fontSize: 15, fontWeight: '700', color: '#2c3e50' },
  clientSub: { fontSize: 12, color: '#7f8c8d', marginTop: 2 },
  saldoText: { fontSize: 15, fontWeight: '800', color: '#c0392b' },
  metaText: { fontSize: 11, color: '#7f8c8d' },
  stopActions: { flexDirection: 'row', gap: 8, marginTop: 10 },
  btnCobrar: {
    flex: 1.2,
    backgroundColor: '#27ae60',
    borderRadius: 8,
    paddingVertical: 9,
    alignItems: 'center',
  },
  btnNovedad: {
    flex: 1.2,
    backgroundColor: '#f1c40f',
    borderRadius: 8,
    paddingVertical: 9,
    alignItems: 'center',
  },
  btnIcon: {
    width: 40,
    backgroundColor: '#ecf0f1',
    borderRadius: 8,
    justifyContent: 'center',
    alignItems: 'center',
  },
  btnIconText: { fontSize: 17 },
  doneCard: {
    backgroundColor: '#eafaf1',
    borderLeftWidth: 4,
    borderLeftColor: '#27ae60',
    borderRadius: 8,
    padding: 10,
    marginBottom: 8,
  },
  doneName: { fontWeight: '700', color: '#1e8449' },
  doneSub: { fontSize: 12, color: '#2c3e50', marginTop: 2 },
  modalBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.45)',
    justifyContent: 'center',
    padding: 18,
  },
  modalCard: { backgroundColor: '#fff', borderRadius: 14, padding: 18 },
  modalTitle: { fontSize: 18, fontWeight: '700', color: '#2c3e50' },
  modalSub: { fontSize: 13, color: '#7f8c8d', marginBottom: 10 },
  label: { fontSize: 12, fontWeight: '700', color: '#34495e', marginTop: 10, marginBottom: 4 },
  input: {
    borderWidth: 1,
    borderColor: '#dcdde1',
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    backgroundColor: '#f8f9fa',
  },
  methodRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  methodChip: {
    borderWidth: 1,
    borderColor: '#bdc3c7',
    borderRadius: 16,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  methodChipActive: { backgroundColor: '#3498db', borderColor: '#3498db' },
  methodText: { fontSize: 12, color: '#2c3e50', fontWeight: '600' },
  methodTextActive: { color: '#fff' },
  btnAttach: {
    borderWidth: 1,
    borderColor: '#3498db',
    borderStyle: 'dashed',
    borderRadius: 8,
    paddingVertical: 10,
    alignItems: 'center',
    marginTop: 12,
  },
  modalActions: { flexDirection: 'row', gap: 10, marginTop: 16 },
  btnCancel: {
    flex: 1,
    backgroundColor: '#ecf0f1',
    borderRadius: 8,
    paddingVertical: 11,
    alignItems: 'center',
  },
  btnSave: {
    flex: 1,
    backgroundColor: '#27ae60',
    borderRadius: 8,
    paddingVertical: 11,
    alignItems: 'center',
  },
});

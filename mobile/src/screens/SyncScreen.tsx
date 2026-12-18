import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import {
  clearSession,
  getPendientesSync,
  getResumenCajaHoy,
  getSession,
} from '../db/database';
import { crearCierreApi, logoutApi } from '../services/api';
import { ejecutarSincronizacionCompleta } from '../services/sync';
import { PagoLocal, SessionInfo, VentaLocal, VisitaLocal } from '../types';
import { fechaHoyIso, formatearPesos } from '../utils/helpers';

interface Props {
  session: SessionInfo;
  refreshKey: number;
  onSyncComplete: () => void;
  onLogout: () => void;
}

export default function SyncScreen({ session, refreshKey, onSyncComplete, onLogout }: Props) {
  const [pendientes, setPendientes] = useState<{
    pagos: PagoLocal[];
    visitas: VisitaLocal[];
    ventas: VentaLocal[];
  }>({ pagos: [], visitas: [], ventas: [] });
  const [resumenCaja, setResumenCaja] = useState({ efectivo: 0, digital: 0, total: 0, cantidad: 0 });
  const [lastSync, setLastSync] = useState<string | null>(session.last_sync_at);
  const [syncing, setSyncing] = useState(false);

  // Cierre de caja rápido
  const [gastosRuta, setGastosRuta] = useState('0');
  const [efectivoEntregado, setEfectivoEntregado] = useState('0');
  const [obsCierre, setObsCierre] = useState('');
  const [sendingCierre, setSendingCierre] = useState(false);

  const cargarEstado = useCallback(async () => {
    const [p, caja, sess] = await Promise.all([
      getPendientesSync(),
      getResumenCajaHoy(),
      getSession(),
    ]);
    setPendientes(p);
    setResumenCaja(caja);
    setLastSync(sess?.last_sync_at ?? null);
    setEfectivoEntregado(caja.efectivo.toFixed(2));
  }, []);

  useEffect(() => {
    cargarEstado();
  }, [refreshKey]);

  const totalPendientes =
    pendientes.pagos.length + pendientes.visitas.length + pendientes.ventas.length;

  const handleSincronizar = async () => {
    setSyncing(true);
    try {
      const res = await ejecutarSincronizacionCompleta();
      await cargarEstado();
      onSyncComplete();
      const detalleErrores = res.errorMessages.length
        ? `\n\nErrores (${res.pushedErrors}):\n${res.errorMessages.join('\n')}`
        : '';
      Alert.alert(
        'Sincronización completada',
        `Enviados: ${res.pushedSynced}\nDuplicados ignorados: ${res.pushedDuplicates}\nClientes en SQLite: ${res.pulledClientes}\nCuotas pendientes: ${res.pulledCuotas}${detalleErrores}`
      );
    } catch (err: any) {
      Alert.alert('Sin conexión / Error', err?.message || 'No se pudo conectar al servidor.');
    } finally {
      setSyncing(false);
    }
  };

  const handleEnviarCierre = async () => {
    if (pendientes.pagos.length > 0) {
      Alert.alert(
        'Sincroniza primero',
        'Tienes pagos locales pendientes por subir. Presiona "Sincronizar Jornada" antes de enviar el cierre de caja.'
      );
      return;
    }
    setSendingCierre(true);
    try {
      const resp = await crearCierreApi(session.server_url, session.token, {
        fecha: fechaHoyIso(),
        gastos_ruta: parseFloat(gastosRuta) || 0,
        efectivo_entregado: parseFloat(efectivoEntregado) || 0,
        observaciones: obsCierre.trim(),
      });
      Alert.alert(
        'Cierre de caja enviado',
        `Total recaudado: ${formatearPesos(resp.cierre.total_recaudado)}\nDiferencia: ${formatearPesos(resp.cierre.diferencia)}`
      );
    } catch (err: any) {
      Alert.alert('Error en cierre', err?.message || 'No se pudo enviar el cierre de caja.');
    } finally {
      setSendingCierre(false);
    }
  };

  const handleLogout = () => {
    const msg =
      totalPendientes > 0
        ? `Tienes ${totalPendientes} registro(s) sin sincronizar en SQLite. ¿Seguro que deseas cerrar sesión?`
        : '¿Deseas cerrar sesión en este dispositivo?';
    Alert.alert('Cerrar sesión', msg, [
      { text: 'Cancelar', style: 'cancel' },
      {
        text: 'Salir',
        style: 'destructive',
        onPress: async () => {
          await logoutApi(session.server_url, session.token);
          await clearSession();
          onLogout();
        },
      },
    ]);
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.scroll}>
      {/* Estado SQLite */}
      <View style={styles.card}>
        <Text style={styles.title}>Sincronización SQLite ⇄ Servidor</Text>
        <Text style={styles.meta}>Usuario: {session.user.username} ({session.user.role.toUpperCase()})</Text>
        <Text style={styles.meta}>Servidor: {session.server_url}</Text>
        <Text style={styles.meta}>Última sync: {lastSync ? lastSync.replace('T', ' ').slice(0, 19) : 'Nunca'}</Text>

        <View style={styles.statsRow}>
          <View style={styles.statBox}>
            <Text style={styles.statNum}>{pendientes.pagos.length}</Text>
            <Text style={styles.statLabel}>Pagos</Text>
          </View>
          <View style={styles.statBox}>
            <Text style={styles.statNum}>{pendientes.visitas.length}</Text>
            <Text style={styles.statLabel}>Visitas</Text>
          </View>
          <View style={styles.statBox}>
            <Text style={styles.statNum}>{pendientes.ventas.length}</Text>
            <Text style={styles.statLabel}>Ventas</Text>
          </View>
        </View>

        <TouchableOpacity
          style={[styles.btnSync, syncing && { opacity: 0.65 }]}
          onPress={handleSincronizar}
          disabled={syncing}
        >
          {syncing ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={styles.btnWhiteText}>
              🔄 Sincronizar Jornada ({totalPendientes} pendiente{totalPendientes === 1 ? '' : 's'})
            </Text>
          )}
        </TouchableOpacity>
      </View>

      {/* Cierre de Caja del Día (cobrador / admin) */}
      {(session.user.role === 'cobrador' || session.user.role === 'admin') && (
        <View style={styles.card}>
          <Text style={styles.title}>Cuadre y Cierre de Caja Hoy</Text>
          <Text style={styles.meta}>
            Efectivo: <Text style={{ fontWeight: '700', color: '#27ae60' }}>{formatearPesos(resumenCaja.efectivo)}</Text> ·
            Digital: <Text style={{ fontWeight: '700', color: '#2980b9' }}>{formatearPesos(resumenCaja.digital)}</Text>
          </Text>

          <Text style={styles.label}>Gastos de ruta ($)</Text>
          <TextInput style={styles.input} keyboardType="numeric" value={gastosRuta} onChangeText={setGastosRuta} />

          <Text style={styles.label}>Efectivo entregado ($)</Text>
          <TextInput
            style={styles.input}
            keyboardType="numeric"
            value={efectivoEntregado}
            onChangeText={setEfectivoEntregado}
          />

          <Text style={styles.label}>Observaciones</Text>
          <TextInput
            style={styles.input}
            value={obsCierre}
            onChangeText={setObsCierre}
            placeholder="Ej. Gasolina, peaje..."
          />

          <TouchableOpacity
            style={[styles.btnDark, sendingCierre && { opacity: 0.65 }]}
            onPress={handleEnviarCierre}
            disabled={sendingCierre}
          >
            <Text style={styles.btnWhiteText}>
              {sendingCierre ? 'Enviando...' : '🧮 Enviar Cierre de Caja'}
            </Text>
          </TouchableOpacity>
        </View>
      )}

      {/* Errores de sincronización si existen */}
      {[...pendientes.pagos, ...pendientes.visitas, ...pendientes.ventas]
        .filter((x) => x.sync_error)
        .map((x) => (
          <View key={x.client_uuid} style={styles.errorCard}>
            <Text style={styles.errorTitle}>Error al sincronizar ({x.cliente_nombre})</Text>
            <Text style={styles.errorMsg}>{x.sync_error}</Text>
          </View>
        ))}

      <TouchableOpacity style={styles.btnLogout} onPress={handleLogout}>
        <Text style={styles.btnLogoutText}>Cerrar Sesión</Text>
      </TouchableOpacity>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f0f2f5' },
  scroll: { padding: 14, paddingBottom: 30 },
  card: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 16,
    marginBottom: 14,
    elevation: 2,
  },
  title: { fontSize: 17, fontWeight: '800', color: '#2c3e50', marginBottom: 6 },
  meta: { fontSize: 13, color: '#555', marginBottom: 3 },
  statsRow: { flexDirection: 'row', gap: 10, marginVertical: 12 },
  statBox: {
    flex: 1,
    backgroundColor: '#f8f9fa',
    borderRadius: 10,
    paddingVertical: 10,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#e9ecef',
  },
  statNum: { fontSize: 22, fontWeight: '800', color: '#2c3e50' },
  statLabel: { fontSize: 12, color: '#7f8c8d' },
  btnSync: {
    backgroundColor: '#3498db',
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
  },
  btnDark: {
    backgroundColor: '#2c3e50',
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
    marginTop: 12,
  },
  btnWhiteText: { color: '#fff', fontWeight: '700', fontSize: 15 },
  label: { fontSize: 12, fontWeight: '700', color: '#34495e', marginTop: 10, marginBottom: 4 },
  input: {
    borderWidth: 1,
    borderColor: '#dcdde1',
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    backgroundColor: '#f8f9fa',
  },
  errorCard: {
    backgroundColor: '#fadbd8',
    borderRadius: 8,
    padding: 10,
    marginBottom: 10,
  },
  errorTitle: { fontWeight: '700', color: '#922b21' },
  errorMsg: { fontSize: 12, color: '#922b21' },
  btnLogout: {
    borderWidth: 1,
    borderColor: '#e74c3c',
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
    marginTop: 6,
  },
  btnLogoutText: { color: '#e74c3c', fontWeight: '700' },
});

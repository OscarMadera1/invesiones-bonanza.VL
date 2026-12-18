import { StatusBar } from 'expo-status-bar';
import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  SafeAreaView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { getPendientesSync, getSession, initDatabase } from './src/db/database';
import LoginScreen from './src/screens/LoginScreen';
import RutaCobroScreen from './src/screens/RutaCobroScreen';
import SyncScreen from './src/screens/SyncScreen';
import VentasScreen from './src/screens/VentasScreen';
import { SessionInfo } from './src/types';

type TabKey = 'cobros' | 'ventas' | 'sync';

export default function App() {
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('cobros');
  const [refreshKey, setRefreshKey] = useState(0);
  const [pendingCount, setPendingCount] = useState(0);

  const actualizarPendientes = useCallback(async () => {
    const p = await getPendientesSync();
    setPendingCount(p.pagos.length + p.visitas.length + p.ventas.length);
  }, []);

  useEffect(() => {
    (async () => {
      await initDatabase();
      const sess = await getSession();
      if (sess) {
        setSession(sess);
        setActiveTab(sess.user.role === 'vendedor' ? 'ventas' : 'cobros');
        await actualizarPendientes();
      }
      setReady(true);
    })();
  }, [actualizarPendientes]);

  const triggerRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
    actualizarPendientes();
  }, [actualizarPendientes]);

  if (!ready) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#3498db" />
        <Text style={{ marginTop: 10, color: '#555' }}>Inicializando base SQLite...</Text>
      </View>
    );
  }

  if (!session) {
    return (
      <>
        <StatusBar style="light" />
        <LoginScreen
          onLoginSuccess={(sess) => {
            setSession(sess);
            setActiveTab(sess.user.role === 'vendedor' ? 'ventas' : 'cobros');
            triggerRefresh();
          }}
        />
      </>
    );
  }

  const role = session.user.role;
  const canCobros = role === 'admin' || role === 'cobrador';
  const canVentas = role === 'admin' || role === 'vendedor';

  return (
    <SafeAreaView style={styles.root}>
      <StatusBar style="light" />
      <View style={styles.header}>
        <View>
          <Text style={styles.headerTitle}>Inversiones Bonanza</Text>
          <Text style={styles.headerSub}>
            {session.user.username.toUpperCase()} · {role.toUpperCase()} · SQLite Offline
          </Text>
        </View>
        {pendingCount > 0 && (
          <TouchableOpacity style={styles.pendingPill} onPress={() => setActiveTab('sync')}>
            <Text style={styles.pendingPillText}>{pendingCount} por enviar</Text>
          </TouchableOpacity>
        )}
      </View>

      <View style={{ flex: 1 }}>
        {activeTab === 'cobros' && canCobros && (
          <RutaCobroScreen refreshKey={refreshKey} onDataChanged={triggerRefresh} />
        )}
        {activeTab === 'ventas' && canVentas && (
          <VentasScreen refreshKey={refreshKey} onDataChanged={triggerRefresh} />
        )}
        {activeTab === 'sync' && (
          <SyncScreen
            session={session}
            refreshKey={refreshKey}
            onSyncComplete={triggerRefresh}
            onLogout={() => {
              setSession(null);
              setPendingCount(0);
            }}
          />
        )}
      </View>

      <View style={styles.tabBar}>
        {canCobros && (
          <TouchableOpacity
            style={[styles.tabItem, activeTab === 'cobros' && styles.tabActive]}
            onPress={() => setActiveTab('cobros')}
          >
            <Text style={[styles.tabText, activeTab === 'cobros' && styles.tabTextActive]}>
              🗺️ Ruta Cobro
            </Text>
          </TouchableOpacity>
        )}
        {canVentas && (
          <TouchableOpacity
            style={[styles.tabItem, activeTab === 'ventas' && styles.tabActive]}
            onPress={() => setActiveTab('ventas')}
          >
            <Text style={[styles.tabText, activeTab === 'ventas' && styles.tabTextActive]}>
              🛒 Ventas
            </Text>
          </TouchableOpacity>
        )}
        <TouchableOpacity
          style={[styles.tabItem, activeTab === 'sync' && styles.tabActive]}
          onPress={() => setActiveTab('sync')}
        >
          <Text style={[styles.tabText, activeTab === 'sync' && styles.tabTextActive]}>
            🔄 Sincronizar{pendingCount > 0 ? ` (${pendingCount})` : ''}
          </Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#2c3e50' },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#f0f2f5' },
  header: {
    backgroundColor: '#2c3e50',
    paddingHorizontal: 16,
    paddingVertical: 12,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  headerTitle: { color: '#fff', fontSize: 18, fontWeight: '800' },
  headerSub: { color: '#bdc3c7', fontSize: 11, marginTop: 2 },
  pendingPill: {
    backgroundColor: '#e74c3c',
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  pendingPillText: { color: '#fff', fontWeight: '700', fontSize: 12 },
  tabBar: {
    flexDirection: 'row',
    backgroundColor: '#fff',
    borderTopWidth: 1,
    borderTopColor: '#dcdde1',
  },
  tabItem: { flex: 1, paddingVertical: 13, alignItems: 'center' },
  tabActive: { borderTopWidth: 3, borderTopColor: '#3498db' },
  tabText: { fontSize: 13, fontWeight: '600', color: '#7f8c8d' },
  tabTextActive: { color: '#2c3e50', fontWeight: '800' },
});

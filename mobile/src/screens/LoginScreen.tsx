import React, { useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { savePullData, saveSession } from '../db/database';
import { loginApi, syncPullApi } from '../services/api';
import { SessionInfo } from '../types';
import { fechaHoyIso } from '../utils/helpers';

interface Props {
  onLoginSuccess: (session: SessionInfo) => void;
}

export default function LoginScreen({ onLoginSuccess }: Props) {
  const [serverUrl, setServerUrl] = useState(
    Platform.OS === 'android' ? 'http://10.0.2.2:8000' : 'http://127.0.0.1:8000'
  );
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  const handleLogin = async () => {
    if (!serverUrl.trim() || !username.trim() || !password) {
      Alert.alert('Campos requeridos', 'Ingresa la URL del servidor, tu usuario y contraseña.');
      return;
    }

    setLoading(true);
    try {
      const { token, user } = await loginApi(serverUrl, username.trim(), password);
      await saveSession(serverUrl.trim(), token, user);

      // Descargar inmediatamente la base de datos inicial para trabajar offline
      try {
        const pullData = await syncPullApi(serverUrl.trim(), token, fechaHoyIso());
        await savePullData(pullData);
      } catch {
        // Si falla la primera descarga, el usuario igual entra y puede sincronizar luego
      }

      onLoginSuccess({
        server_url: serverUrl.trim(),
        token,
        user,
        last_sync_at: new Date().toISOString(),
        fecha_jornada: fechaHoyIso(),
      });
    } catch (err: any) {
      Alert.alert('Error de acceso', err?.message || 'No se pudo iniciar sesión.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <View style={styles.card}>
        <View style={styles.logoCircle}>
          <Text style={styles.logoText}>IB</Text>
        </View>
        <Text style={styles.title}>Inversiones Bonanza</Text>
        <Text style={styles.subtitle}>App Offline de Cobros y Ventas (SQLite)</Text>

        <Text style={styles.label}>Servidor Django (IP o dominio)</Text>
        <TextInput
          style={styles.input}
          value={serverUrl}
          onChangeText={setServerUrl}
          placeholder="http://192.168.1.10:8000"
          autoCapitalize="none"
          autoCorrect={false}
        />

        <Text style={styles.label}>Usuario</Text>
        <TextInput
          style={styles.input}
          value={username}
          onChangeText={setUsername}
          placeholder="Ej. jorge_cobrador"
          autoCapitalize="none"
          autoCorrect={false}
        />

        <Text style={styles.label}>Contraseña</Text>
        <TextInput
          style={styles.input}
          value={password}
          onChangeText={setPassword}
          placeholder="••••••••"
          secureTextEntry
        />

        <TouchableOpacity
          style={[styles.button, loading && styles.buttonDisabled]}
          onPress={handleLogin}
          disabled={loading}
        >
          {loading ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={styles.buttonText}>Iniciar Sesión y Descargar Ruta</Text>
          )}
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#2c3e50',
    justifyContent: 'center',
    padding: 20,
  },
  card: {
    backgroundColor: '#fff',
    borderRadius: 16,
    padding: 24,
    elevation: 5,
    shadowColor: '#000',
    shadowOpacity: 0.2,
    shadowRadius: 10,
  },
  logoCircle: {
    width: 68,
    height: 68,
    borderRadius: 34,
    backgroundColor: '#f39c12',
    alignSelf: 'center',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 12,
  },
  logoText: { color: '#fff', fontSize: 28, fontWeight: '800' },
  title: { fontSize: 22, fontWeight: '700', color: '#2c3e50', textAlign: 'center' },
  subtitle: { fontSize: 13, color: '#7f8c8d', textAlign: 'center', marginBottom: 20 },
  label: { fontSize: 13, fontWeight: '600', color: '#34495e', marginBottom: 4, marginTop: 10 },
  input: {
    borderWidth: 1,
    borderColor: '#dcdde1',
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 15,
    backgroundColor: '#f8f9fa',
  },
  button: {
    backgroundColor: '#3498db',
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
    marginTop: 22,
  },
  buttonDisabled: { opacity: 0.65 },
  buttonText: { color: '#fff', fontSize: 16, fontWeight: '700' },
});

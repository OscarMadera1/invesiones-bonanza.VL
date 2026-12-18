import * as Location from 'expo-location';
import { Linking } from 'react-native';
import { ParadaRuta } from '../types';

export function generarUuid(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function fechaHoyIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function formatearPesos(valor: number): string {
  const num = Number.isFinite(valor) ? valor : 0;
  return '$' + num.toLocaleString('es-CO', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

export function distanciaHaversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371.0;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export async function obtenerGpsActual(): Promise<{ lat: number; lon: number } | null> {
  try {
    const { status } = await Location.requestForegroundPermissionsAsync();
    if (status !== 'granted') return null;
    const pos = await Location.getCurrentPositionAsync({
      accuracy: Location.Accuracy.Balanced,
    });
    return {
      lat: Number(pos.coords.latitude.toFixed(7)),
      lon: Number(pos.coords.longitude.toFixed(7)),
    };
  } catch {
    return null;
  }
}

export function normalizarTelefono(telefono: string): string {
  const digits = (telefono || '').replace(/\D+/g, '');
  if (digits.length < 7) return '';
  if (digits.length === 10 && !digits.startsWith('57')) {
    return `57${digits}`;
  }
  return digits;
}

export async function abrirWhatsApp(telefono: string, mensaje: string): Promise<boolean> {
  const numero = normalizarTelefono(telefono);
  if (!numero) return false;
  const url = `https://wa.me/${numero}?text=${encodeURIComponent(mensaje)}`;
  try {
    await Linking.openURL(url);
    return true;
  } catch {
    return false;
  }
}

export async function abrirGoogleMapsParada(lat: number, lon: number): Promise<void> {
  const url = `https://www.google.com/maps/search/?api=1&query=${lat.toFixed(7)},${lon.toFixed(7)}`;
  await Linking.openURL(url);
}

export async function abrirGoogleMapsRuta(
  paradas: ParadaRuta[],
  origin: { lat: number; lon: number } | null
): Promise<boolean> {
  const conGps = paradas.filter((p) => p.cliente.lat !== null && p.cliente.lon !== null);
  if (!conGps.length) return false;

  const pts = conGps.map((p) => `${p.cliente.lat!.toFixed(7)},${p.cliente.lon!.toFixed(7)}`);
  let url = '';

  if (origin) {
    const dest = pts[pts.length - 1];
    const waypoints = pts.slice(0, -1).slice(0, 9);
    const wpParam = waypoints.length ? `&waypoints=${encodeURIComponent(waypoints.join('|'))}` : '';
    url = `https://www.google.com/maps/dir/?api=1&origin=${origin.lat.toFixed(7)},${origin.lon.toFixed(7)}&destination=${dest}${wpParam}&travelmode=driving`;
  } else if (pts.length === 1) {
    url = `https://www.google.com/maps/search/?api=1&query=${pts[0]}`;
  } else {
    const waypoints = pts.slice(1, -1).slice(0, 9);
    const wpParam = waypoints.length ? `&waypoints=${encodeURIComponent(waypoints.join('|'))}` : '';
    url = `https://www.google.com/maps/dir/?api=1&origin=${pts[0]}&destination=${pts[pts.length - 1]}${wpParam}&travelmode=driving`;
  }

  await Linking.openURL(url);
  return true;
}

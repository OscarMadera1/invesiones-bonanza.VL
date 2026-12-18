import { UserInfo } from '../types';

function limpiarUrl(url: string): string {
  return url.trim().replace(/\/+$/, '');
}

async function apiFetch(serverUrl: string, path: string, options: RequestInit = {}, token?: string) {
  const base = limpiarUrl(serverUrl);
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);

  try {
    const res = await fetch(`${base}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    });
    const text = await res.text();
    let json: any = {};
    try {
      json = text ? JSON.parse(text) : {};
    } catch {
      throw new Error(`Respuesta inválida del servidor (HTTP ${res.status}).`);
    }
    if (!res.ok) {
      throw new Error(json.error || `Error del servidor (HTTP ${res.status}).`);
    }
    return json;
  } catch (err: any) {
    if (err?.name === 'AbortError') {
      throw new Error('Tiempo de espera agotado. Verifica tu conexión o la URL del servidor.');
    }
    throw err;
  } finally {
    clearTimeout(timeout);
  }
}

export async function loginApi(
  serverUrl: string,
  username: string,
  password: string
): Promise<{ token: string; user: UserInfo }> {
  const data = await apiFetch(serverUrl, '/api/v1/auth/login/', {
    method: 'POST',
    body: JSON.stringify({ username, password, device_name: 'Bonanza Mobile' }),
  });
  return { token: data.token, user: data.user };
}

export async function logoutApi(serverUrl: string, token: string): Promise<void> {
  try {
    await apiFetch(serverUrl, '/api/v1/auth/logout/', { method: 'POST' }, token);
  } catch {
    // Ignorar fallo de red al cerrar sesión local
  }
}

export async function syncPullApi(serverUrl: string, token: string, fecha?: string): Promise<any> {
  const query = fecha ? `?fecha=${encodeURIComponent(fecha)}` : '';
  return apiFetch(serverUrl, `/api/v1/sync/pull/${query}`, { method: 'GET' }, token);
}

export async function syncPushApi(serverUrl: string, token: string, batch: any): Promise<any> {
  return apiFetch(
    serverUrl,
    '/api/v1/sync/push/',
    {
      method: 'POST',
      body: JSON.stringify(batch),
    },
    token
  );
}

export async function crearCierreApi(
  serverUrl: string,
  token: string,
  payload: { fecha?: string; gastos_ruta: number; efectivo_entregado: number; observaciones: string }
): Promise<any> {
  return apiFetch(
    serverUrl,
    '/api/v1/cierre/crear/',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
    token
  );
}

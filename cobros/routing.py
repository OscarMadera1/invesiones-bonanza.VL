import math
from collections import OrderedDict
from decimal import Decimal
from urllib.parse import urlencode


def distancia_haversine_km(lat1, lon1, lat2, lon2):
    """Calcula la distancia en kilómetros entre dos coordenadas GPS usando la fórmula de Haversine."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _distancia_total(ruta, punto_inicio=None):
    if not ruta:
        return 0.0
    total = 0.0
    if punto_inicio is not None:
        total += distancia_haversine_km(punto_inicio[0], punto_inicio[1], ruta[0]['lat'], ruta[0]['lon'])
    for i in range(len(ruta) - 1):
        total += distancia_haversine_km(ruta[i]['lat'], ruta[i]['lon'], ruta[i + 1]['lat'], ruta[i + 1]['lon'])
    return total


def _vecino_mas_cercano(paradas, indice_inicial=None, punto_inicio=None):
    restantes = list(paradas)
    ruta = []

    if punto_inicio is not None:
        actual_lat, actual_lon = punto_inicio
    else:
        idx = indice_inicial if indice_inicial is not None else 0
        primera = restantes.pop(idx)
        ruta.append(primera)
        actual_lat, actual_lon = primera['lat'], primera['lon']

    while restantes:
        mejor_idx = min(
            range(len(restantes)),
            key=lambda i: distancia_haversine_km(actual_lat, actual_lon, restantes[i]['lat'], restantes[i]['lon']),
        )
        siguiente = restantes.pop(mejor_idx)
        ruta.append(siguiente)
        actual_lat, actual_lon = siguiente['lat'], siguiente['lon']

    return ruta


def _mejorar_2opt(ruta, punto_inicio=None):
    """Refina un recorrido abierto con intercambios 2-opt hasta converger."""
    n = len(ruta)
    if n < 3:
        return ruta

    mejor = list(ruta)
    mejor_dist = _distancia_total(mejor, punto_inicio=punto_inicio)
    mejoro = True
    iteraciones = 0

    while mejoro and iteraciones < 200:
        mejoro = False
        iteraciones += 1
        inicio_i = 0 if punto_inicio is not None else 1
        for i in range(inicio_i, n - 1):
            for k in range(i + 1, n):
                candidata = mejor[:i] + list(reversed(mejor[i : k + 1])) + mejor[k + 1 :]
                dist = _distancia_total(candidata, punto_inicio=punto_inicio)
                if dist + 1e-6 < mejor_dist:
                    mejor = candidata
                    mejor_dist = dist
                    mejoro = True
                    break
            if mejoro:
                break

    return mejor


def optimizar_paradas(paradas, punto_inicio=None):
    """
    Ordena una lista de dicts de paradas (cada uno con 'lat' y 'lon') para minimizar
    la distancia total del recorrido usando Vecino más cercano + mejora 2-opt.
    """
    if len(paradas) <= 1:
        return list(paradas)

    if punto_inicio is not None:
        inicial = _vecino_mas_cercano(paradas, punto_inicio=punto_inicio)
        return _mejorar_2opt(inicial, punto_inicio=punto_inicio)

    # Sin punto de inicio fijo: probar varios nodos de arranque (todos si <= 25) y elegir el mejor
    candidatos_inicio = range(len(paradas)) if len(paradas) <= 25 else [0]
    mejor_ruta = None
    mejor_dist = float('inf')

    for idx in candidatos_inicio:
        ruta_cand = _vecino_mas_cercano(paradas, indice_inicial=idx)
        ruta_cand = _mejorar_2opt(ruta_cand, punto_inicio=None)
        dist = _distancia_total(ruta_cand, punto_inicio=None)
        if dist < mejor_dist:
            mejor_dist = dist
            mejor_ruta = ruta_cand

    return mejor_ruta


def construir_url_google_maps(paradas_ordenadas, punto_inicio=None):
    """Construye un enlace de navegación paso a paso en Google Maps con las paradas optimizadas."""
    if not paradas_ordenadas:
        return ''

    puntos = [f"{p['lat']:.7f},{p['lon']:.7f}" for p in paradas_ordenadas]

    if punto_inicio is not None:
        origin = f"{punto_inicio[0]:.7f},{punto_inicio[1]:.7f}"
        destination = puntos[-1]
        waypoints = puntos[:-1]
    elif len(puntos) == 1:
        return f"https://www.google.com/maps/search/?api=1&query={puntos[0]}"
    else:
        origin = puntos[0]
        destination = puntos[-1]
        waypoints = puntos[1:-1]

    params = {
        'api': '1',
        'origin': origin,
        'destination': destination,
        'travelmode': 'driving',
    }
    if waypoints:
        # Google Maps soporta hasta 9 waypoints en la mayoría de navegadores móviles
        params['waypoints'] = '|'.join(waypoints[:9])

    return f"https://www.google.com/maps/dir/?{urlencode(params)}"


def construir_paradas_ruta(cuotas_pendientes, punto_inicio=None):
    """
    Agrupa cuotas pendientes por cliente, resuelve sus coordenadas efectivas,
    optimiza el recorrido y calcula distancias tramo a tramo.
    """
    por_cliente = OrderedDict()

    for cuota in cuotas_pendientes:
        cliente = cuota.cliente
        if cliente.id not in por_cliente:
            por_cliente[cliente.id] = {
                'cliente': cliente,
                'cuotas': [],
                'saldo_total': Decimal('0.00'),
                'tiene_vencida': False,
                'cuota_principal': cuota,
            }
        grupo = por_cliente[cliente.id]
        grupo['cuotas'].append(cuota)
        grupo['saldo_total'] += cuota.saldo_pendiente
        if cuota.esta_vencida:
            grupo['tiene_vencida'] = True

    con_gps = []
    sin_gps = []

    for grupo in por_cliente.values():
        coords = grupo['cliente'].coordenadas_efectivas
        if coords is not None:
            grupo['lat'], grupo['lon'] = coords
            con_gps.append(grupo)
        else:
            sin_gps.append(grupo)

    ordenadas = optimizar_paradas(con_gps, punto_inicio=punto_inicio)

    distancia_total = 0.0
    prev_coords = punto_inicio
    for idx, parada in enumerate(ordenadas, start=1):
        parada['orden'] = idx
        if prev_coords is not None:
            tramo = distancia_haversine_km(prev_coords[0], prev_coords[1], parada['lat'], parada['lon'])
        else:
            tramo = 0.0
        parada['distancia_tramo_km'] = round(tramo, 2)
        distancia_total += tramo
        prev_coords = (parada['lat'], parada['lon'])

    return {
        'paradas_ordenadas': ordenadas,
        'paradas_sin_gps': sin_gps,
        'distancia_total_km': round(distancia_total, 2),
        'google_maps_url': construir_url_google_maps(ordenadas, punto_inicio=punto_inicio),
    }

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import {
  getClientes,
  getMunicipios,
  getProductos,
  getStockProducto,
  getVentasLocalesRecientes,
  getZonas,
  registrarVentaLocal,
} from '../db/database';
import {
  ClienteLocal,
  MunicipioLocal,
  ProductoLocal,
  VentaDetalleItem,
  VentaLocal,
  ZonaLocal,
} from '../types';
import { formatearPesos, generarUuid, obtenerGpsActual } from '../utils/helpers';

interface Props {
  refreshKey: number;
  onDataChanged: () => void;
}

export default function VentasScreen({ refreshKey, onDataChanged }: Props) {
  const [clientes, setClientes] = useState<ClienteLocal[]>([]);
  const [zonas, setZonas] = useState<ZonaLocal[]>([]);
  const [municipios, setMunicipios] = useState<MunicipioLocal[]>([]);
  const [productos, setProductos] = useState<ProductoLocal[]>([]);
  const [ventasLocales, setVentasLocales] = useState<VentaLocal[]>([]);

  const [clienteSel, setClienteSel] = useState<ClienteLocal | null>(null);
  const [zonaSel, setZonaSel] = useState<ZonaLocal | null>(null);
  const [productoSel, setProductoSel] = useState<ProductoLocal | null>(null);
  const [stockProd, setStockProd] = useState<number>(0);
  const [cantidadStr, setCantidadStr] = useState('1');
  const [carrito, setCarrito] = useState<VentaDetalleItem[]>([]);

  const [descuentoStr, setDescuentoStr] = useState('0');
  const [tipoVenta, setTipoVenta] = useState<'contado' | 'credito'>('credito');
  const [cuotaInicialStr, setCuotaInicialStr] = useState('0');
  const [numCuotasStr, setNumCuotasStr] = useState('4');
  const [periodicidad, setPeriodicidad] = useState<'diaria' | 'semanal' | 'quincenal' | 'mensual'>('semanal');

  const cargarCatalogos = useCallback(async () => {
    const [clis, zons, muns, prods, vLoc] = await Promise.all([
      getClientes(),
      getZonas(),
      getMunicipios(),
      getProductos(),
      getVentasLocalesRecientes(),
    ]);
    setClientes(clis);
    setZonas(zons);
    setMunicipios(muns);
    setProductos(prods);
    setVentasLocales(vLoc);
    if (!clienteSel && clis.length) setClienteSel(clis[0]);
    if (!zonaSel && zons.length) setZonaSel(zons[0]);
    if (!productoSel && prods.length) setProductoSel(prods[0]);
  }, []);

  useEffect(() => {
    cargarCatalogos();
  }, [refreshKey]);

  useEffect(() => {
    (async () => {
      if (zonaSel && productoSel) {
        setStockProd(await getStockProducto(zonaSel.bodega_id, productoSel.id));
      } else {
        setStockProd(0);
      }
    })();
  }, [zonaSel, productoSel, ventasLocales]);

  const agregarAlCarrito = () => {
    if (!productoSel) return;
    const cant = parseInt(cantidadStr, 10) || 0;
    if (cant <= 0) {
      Alert.alert('Cantidad inválida', 'Ingresa al menos 1 unidad.');
      return;
    }
    const existente = carrito.find((i) => i.producto_id === productoSel.id);
    const totalSolicitado = (existente ? existente.cantidad : 0) + cant;
    if (totalSolicitado > stockProd) {
      Alert.alert('Stock insuficiente', `Disponible en bodega: ${stockProd}.`);
      return;
    }

    if (existente) {
      setCarrito(
        carrito.map((i) => (i.producto_id === productoSel.id ? { ...i, cantidad: totalSolicitado } : i))
      );
    } else {
      setCarrito([
        ...carrito,
        {
          producto_id: productoSel.id,
          nombre: productoSel.nombre,
          cantidad: cant,
          precio_unitario: productoSel.precio_venta,
        },
      ]);
    }
    setCantidadStr('1');
  };

  const subtotal = carrito.reduce((acc, i) => acc + i.precio_unitario * i.cantidad, 0);
  const descuentoPct = Math.max(0, Math.min(100, parseFloat(descuentoStr) || 0));
  const totalFinal = Math.max(0, subtotal * (1 - descuentoPct / 100));
  const cuotaInicial = Math.max(0, parseFloat(cuotaInicialStr) || 0);
  const numCuotas = Math.max(1, parseInt(numCuotasStr, 10) || 1);
  const valorCuota = tipoVenta === 'credito' ? Math.max(0, totalFinal - cuotaInicial) / numCuotas : 0;

  const guardarVentaOffline = async () => {
    if (!clienteSel || !zonaSel) {
      Alert.alert('Datos incompletos', 'Selecciona cliente y zona.');
      return;
    }
    if (!carrito.length) {
      Alert.alert('Sin productos', 'Agrega al menos un producto al detalle.');
      return;
    }
    if (tipoVenta === 'credito' && cuotaInicial > totalFinal) {
      Alert.alert('Cuota inicial inválida', 'La cuota inicial no puede superar el total.');
      return;
    }

    try {
      const gps = await obtenerGpsActual();
      const municipioId = clienteSel.municipio_id || municipios[0]?.id || 1;
      await registrarVentaLocal(
        {
          client_uuid: generarUuid(),
          cliente_id: clienteSel.id,
          cliente_nombre: `${clienteSel.nombre} ${clienteSel.apellido}`,
          municipio_id: municipioId,
          zona_id: zonaSel.id,
          descuento: descuentoPct,
          tipo_venta: tipoVenta,
          cuota_inicial: tipoVenta === 'credito' ? cuotaInicial : 0,
          numero_cuotas: tipoVenta === 'credito' ? numCuotas : 1,
          periodicidad,
          latitud: gps?.lat ?? null,
          longitud: gps?.lon ?? null,
          detalles_json: JSON.stringify(carrito),
          total_estimado: Number(totalFinal.toFixed(2)),
          fecha_creacion: new Date().toISOString(),
        },
        zonaSel.bodega_id
      );

      setCarrito([]);
      setDescuentoStr('0');
      setCuotaInicialStr('0');
      await cargarCatalogos();
      onDataChanged();
      Alert.alert(
        'Venta guardada en SQLite',
        'El stock local se actualizó. Sincroniza cuando tengas internet para enviarla al servidor.'
      );
    } catch (err: any) {
      Alert.alert('Error', err?.message || 'No se pudo guardar la venta.');
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.scroll}>
      <Text style={styles.title}>Nueva Venta Offline (SQLite)</Text>

      <Text style={styles.label}>Cliente</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.rowScroll}>
        {clientes.map((c) => (
          <TouchableOpacity
            key={c.id}
            style={[styles.chip, clienteSel?.id === c.id && styles.chipActive]}
            onPress={() => setClienteSel(c)}
          >
            <Text style={[styles.chipText, clienteSel?.id === c.id && styles.chipTextActive]}>
              {c.nombre} {c.apellido} {c.en_mora ? '🔴' : ''}
            </Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      {clienteSel && clienteSel.en_mora === 1 && (
        <View style={styles.moraAlert}>
          <Text style={styles.moraText}>
            ⚠️ Atención: este cliente tiene cuotas vencidas (Saldo: {formatearPesos(clienteSel.saldo_pendiente)}).
          </Text>
        </View>
      )}

      <Text style={styles.label}>Zona / Bodega</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.rowScroll}>
        {zonas.map((z) => (
          <TouchableOpacity
            key={z.id}
            style={[styles.chip, zonaSel?.id === z.id && styles.chipActive]}
            onPress={() => setZonaSel(z)}
          >
            <Text style={[styles.chipText, zonaSel?.id === z.id && styles.chipTextActive]}>
              {z.nombre} ({z.bodega_nombre})
            </Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      <Text style={styles.label}>Producto (Stock bodega: {stockProd})</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.rowScroll}>
        {productos.map((p) => (
          <TouchableOpacity
            key={p.id}
            style={[styles.chip, productoSel?.id === p.id && styles.chipActive]}
            onPress={() => setProductoSel(p)}
          >
            <Text style={[styles.chipText, productoSel?.id === p.id && styles.chipTextActive]}>
              {p.nombre} ({formatearPesos(p.precio_venta)})
            </Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      <View style={styles.addRow}>
        <TextInput
          style={[styles.input, { flex: 1 }]}
          keyboardType="numeric"
          value={cantidadStr}
          onChangeText={setCantidadStr}
          placeholder="Cant."
        />
        <TouchableOpacity style={styles.btnAdd} onPress={agregarAlCarrito}>
          <Text style={styles.btnWhiteText}>+ Agregar</Text>
        </TouchableOpacity>
      </View>

      {carrito.map((item) => (
        <View key={item.producto_id} style={styles.cartItem}>
          <Text style={{ flex: 1, fontWeight: '600' }}>
            {item.nombre} × {item.cantidad}
          </Text>
          <Text style={{ fontWeight: '700', marginRight: 10 }}>
            {formatearPesos(item.precio_unitario * item.cantidad)}
          </Text>
          <TouchableOpacity onPress={() => setCarrito(carrito.filter((c) => c.producto_id !== item.producto_id))}>
            <Text style={{ color: '#e74c3c', fontWeight: '800' }}>✕</Text>
          </TouchableOpacity>
        </View>
      ))}

      <View style={styles.card}>
        <Text style={styles.label}>Tipo de Venta</Text>
        <View style={styles.inlineRow}>
          {(['contado', 'credito'] as const).map((t) => (
            <TouchableOpacity
              key={t}
              style={[styles.chip, tipoVenta === t && styles.chipActive]}
              onPress={() => setTipoVenta(t)}
            >
              <Text style={[styles.chipText, tipoVenta === t && styles.chipTextActive]}>
                {t === 'contado' ? 'Contado' : 'Crédito'}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        <View style={styles.inlineRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.label}>Descuento (%)</Text>
            <TextInput style={styles.input} keyboardType="numeric" value={descuentoStr} onChangeText={setDescuentoStr} />
          </View>
          {tipoVenta === 'credito' && (
            <View style={{ flex: 1 }}>
              <Text style={styles.label}>Cuota Inicial ($)</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={cuotaInicialStr}
                onChangeText={setCuotaInicialStr}
              />
            </View>
          )}
        </View>

        {tipoVenta === 'credito' && (
          <>
            <View style={styles.inlineRow}>
              <View style={{ flex: 1 }}>
                <Text style={styles.label}>N° Cuotas</Text>
                <TextInput
                  style={styles.input}
                  keyboardType="numeric"
                  value={numCuotasStr}
                  onChangeText={setNumCuotasStr}
                />
              </View>
              <View style={{ flex: 2 }}>
                <Text style={styles.label}>Periodicidad</Text>
                <View style={styles.inlineRow}>
                  {(['diaria', 'semanal', 'quincenal', 'mensual'] as const).map((per) => (
                    <TouchableOpacity
                      key={per}
                      style={[styles.miniChip, periodicidad === per && styles.chipActive]}
                      onPress={() => setPeriodicidad(per)}
                    >
                      <Text style={[styles.miniChipText, periodicidad === per && styles.chipTextActive]}>
                        {per.slice(0, 4)}
                      </Text>
                    </TouchableOpacity>
                  ))}
                </View>
              </View>
            </View>
            <Text style={styles.creditPreview}>
              Valor aprox. cuota: {formatearPesos(valorCuota)} ({numCuotas} cuotas)
            </Text>
          </>
        )}

        <Text style={styles.totalText}>Total Final: {formatearPesos(totalFinal)}</Text>
        <TouchableOpacity style={styles.btnSave} onPress={guardarVentaOffline}>
          <Text style={styles.btnWhiteText}>Guardar Venta en SQLite</Text>
        </TouchableOpacity>
      </View>

      {ventasLocales.length > 0 && (
        <View style={{ marginTop: 16 }}>
          <Text style={styles.sectionTitle}>Ventas Registradas en Móvil</Text>
          {ventasLocales.map((v) => (
            <View key={v.client_uuid} style={styles.localRow}>
              <View style={{ flex: 1 }}>
                <Text style={{ fontWeight: '700', color: '#2c3e50' }}>
                  {v.cliente_nombre} ({v.tipo_venta})
                </Text>
                <Text style={{ fontSize: 12, color: '#7f8c8d' }}>
                  {formatearPesos(v.total_estimado)} · {v.synced ? `Sincronizada (#${v.server_id})` : '⏳ Pendiente de envío'}
                </Text>
                {v.sync_error && <Text style={{ color: '#e74c3c', fontSize: 12 }}>Error: {v.sync_error}</Text>}
              </View>
            </View>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f0f2f5' },
  scroll: { padding: 14, paddingBottom: 30 },
  title: { fontSize: 18, fontWeight: '800', color: '#2c3e50', marginBottom: 8 },
  label: { fontSize: 12, fontWeight: '700', color: '#34495e', marginTop: 10, marginBottom: 4 },
  rowScroll: { marginBottom: 4 },
  chip: {
    backgroundColor: '#fff',
    borderRadius: 18,
    paddingHorizontal: 12,
    paddingVertical: 7,
    marginRight: 8,
    borderWidth: 1,
    borderColor: '#dcdde1',
  },
  chipActive: { backgroundColor: '#2c3e50', borderColor: '#2c3e50' },
  chipText: { fontSize: 13, color: '#2c3e50', fontWeight: '600' },
  chipTextActive: { color: '#fff' },
  miniChip: {
    backgroundColor: '#fff',
    borderRadius: 12,
    paddingHorizontal: 8,
    paddingVertical: 6,
    borderWidth: 1,
    borderColor: '#dcdde1',
  },
  miniChipText: { fontSize: 11, color: '#2c3e50', fontWeight: '600' },
  moraAlert: {
    backgroundColor: '#fadbd8',
    borderRadius: 8,
    padding: 10,
    marginTop: 8,
  },
  moraText: { color: '#922b21', fontWeight: '700', fontSize: 12 },
  addRow: { flexDirection: 'row', gap: 8, marginTop: 8, alignItems: 'center' },
  input: {
    borderWidth: 1,
    borderColor: '#dcdde1',
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    backgroundColor: '#fff',
  },
  btnAdd: {
    backgroundColor: '#3498db',
    borderRadius: 8,
    paddingHorizontal: 16,
    paddingVertical: 11,
  },
  btnWhiteText: { color: '#fff', fontWeight: '700' },
  cartItem: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#fff',
    borderRadius: 8,
    padding: 10,
    marginTop: 6,
  },
  card: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 14,
    marginTop: 12,
    elevation: 2,
  },
  inlineRow: { flexDirection: 'row', gap: 8, flexWrap: 'wrap', marginTop: 4 },
  creditPreview: { color: '#2980b9', fontWeight: '700', marginTop: 8 },
  totalText: { fontSize: 18, fontWeight: '800', color: '#2c3e50', marginTop: 12 },
  btnSave: {
    backgroundColor: '#27ae60',
    borderRadius: 10,
    paddingVertical: 13,
    alignItems: 'center',
    marginTop: 12,
  },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: '#2c3e50', marginBottom: 8 },
  localRow: {
    backgroundColor: '#fff',
    borderRadius: 8,
    padding: 10,
    marginBottom: 8,
  },
});

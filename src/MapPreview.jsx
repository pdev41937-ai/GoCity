import React, { useEffect, useRef, useState } from 'react';
import { useLocale } from './locale';
import { Crosshair, MapPin } from 'lucide-react';
import * as maplibre from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { cityCenter } from './brand';

maplibre.setWorkerUrl(workerUrl);
const tiles = import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

const noDrivers = [];
export default function MapPreview({ route, location, drivers = noDrivers, dark = false, label = 'Ahmedabad', onLocate, searching = false, onPick, pins }) {
  const t = useLocale();
  const container = useRef(null);
  const map = useRef(null);
  const points = useRef([]);
  const [ready, setReady] = useState(false);
  const [failure, setFailure] = useState('');
  const [tileError, setTileError] = useState(false);

  useEffect(() => {
    let instance;
    try {
      instance = new maplibre.Map({
        container: container.current, center: cityCenter, zoom: 12, maxZoom: 19,
        style: {
          version: 8,
          sources: { streets: { type: 'raster', tiles: [tiles], tileSize: 256, maxzoom: 19, attribution: '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>' } },
          layers: [{ id: 'streets', type: 'raster', source: 'streets', paint: { 'raster-saturation': -0.34 } }],
        },
        attributionControl: { compact: true },
      });
    } catch { setFailure('The interactive map is unavailable on this device.'); return; }
    map.current = instance;
    let receivedTile = false;
    instance.on('sourcedata', event => {
      if (event.sourceId === 'streets' && event.tile?.state === 'loaded') {
        receivedTile = true;
        setTileError(false);
      }
    });
    instance.on('error', () => { if (!receivedTile) setTileError(true); });
    instance.addControl(new maplibre.NavigationControl({ showCompass: false }), 'bottom-right');
    instance.on('load', () => {
      instance.addSource('journey', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      instance.addLayer({ id: 'route-outline', type: 'line', source: 'journey', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#fff', 'line-width': 8 } });
      instance.addLayer({ id: 'route-line', type: 'line', source: 'journey', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#2689d9', 'line-width': 5 } });
      setReady(true);
    });
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(container.current);
    return () => { observer.disconnect(); points.current = []; map.current = null; instance.remove(); };
  }, []);

  useEffect(() => {
    if (!ready || !map.current) return;
    map.current.setPaintProperty('streets', 'raster-brightness-max', dark ? 0.5 : 1);
    map.current.setPaintProperty('streets', 'raster-saturation', dark ? -0.75 : -0.34);
  }, [ready, dark]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready || !onPick) return;
    const canvas = instance.getCanvas();
    const pick = ({ lngLat }) => onPick([lngLat.lng, lngLat.lat]);
    canvas.style.cursor = 'crosshair';
    instance.on('click', pick);
    return () => { instance.off('click', pick); canvas.style.cursor = ''; };
  }, [ready, onPick]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready) return;
    const geometry = route?.geometry;
    const canvas = instance.getCanvas();
    delete canvas.dataset.routeRendered;
    function markRoute() {
      if (geometry && instance.queryRenderedFeatures({ layers: ['route-line'] }).length) {
        canvas.dataset.routeRendered = 'true';
        instance.off('idle', markRoute);
      }
    }
    instance.on('idle', markRoute);
    instance.getSource('journey').setData({ type: 'FeatureCollection', features: geometry ? [{ type: 'Feature', geometry, properties: {} }] : [] });
    return () => instance.off('idle', markRoute);
  }, [route?.geometry, ready]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready) return;
    points.current.forEach(marker => marker.remove());
    const markers = [
      ...((route?.pickup_coordinates || pins?.pickup) ? [[route?.pickup_coordinates || pins.pickup, '#2689d9']] : []),
      ...((route?.dropoff_coordinates || pins?.dropoff) ? [[route?.dropoff_coordinates || pins.dropoff, '#172d39']] : []),
      ...(location ? [[location, '#2474b8']] : []),
      ...drivers.filter(d => Number.isFinite(d.longitude) && Number.isFinite(d.latitude)).map(d => [[d.longitude, d.latitude], '#137a58']),
    ];
    points.current = markers.map(([coordinates, color]) => new maplibre.Marker({ color }).setLngLat(coordinates).addTo(instance));
  }, [route, location, drivers, pins, ready]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready) return;
    const coordinates = route?.geometry?.coordinates;
    if (coordinates?.length) {
      const bounds = coordinates.reduce((box, point) => box.extend(point), new maplibre.LngLatBounds(coordinates[0], coordinates[0]));
      instance.fitBounds(bounds, { padding: 72, maxZoom: 15, duration: 500 });
    } else if (location) instance.easeTo({ center: location, zoom: 14, duration: 500 });
  }, [route, location, ready]);

  return <section className="map-wrap" aria-label={t("Interactive map")}>
    <div className="map-canvas" ref={container} />
    <div className="map-label"><MapPin size={16} /> {t(label)}</div>
    {onLocate && <button type="button" className="map-locate icon-btn" onClick={onLocate} aria-label={t("Find my location")} title={t("Find my location")}><Crosshair size={20} /></button>}
    {searching && <span className="search-pulse" aria-hidden="true" />}
    {(failure || tileError || !ready) && <p className="map-feedback" role="status">{failure || (tileError ? 'Street tiles are temporarily unavailable.' : 'Loading map…')}</p>}
  </section>;
}


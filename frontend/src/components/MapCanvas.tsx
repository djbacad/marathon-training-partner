import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { Route } from '../types';

export default function MapCanvas({ route }: { route: Route }) {
  const element = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!element.current || !route.coordinates.length) return;
    const map = L.map(element.current, {
      scrollWheelZoom: false,
      attributionControl: true,
      zoomControl: true,
      keyboard: true,
    });
    map.attributionControl.setPrefix(false);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>',
    }).addTo(map);
    const line = route.coordinates.map(([lon, lat]) => L.latLng(lat, lon));
    L.polyline(line, { color: '#17171a', weight: 8, opacity: 0.9 }).addTo(map);
    const path = L.polyline(line, { color: '#c7b1ff', weight: 4, opacity: 1 }).addTo(map);
    L.circleMarker(line[0], {
      color: '#211c2c',
      fillColor: '#f6f0ff',
      fillOpacity: 1,
      weight: 3,
      radius: 6,
    }).addTo(map);
    const fit = () => {
      map.invalidateSize();
      map.fitBounds(path.getBounds(), { padding: [22, 22], animate: false });
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(element.current);
    return () => {
      observer.disconnect();
      map.remove();
    };
  }, [route.id, route.coordinates]);
  return <div className="route-map" ref={element} role="region" aria-label={'Map of ' + route.name} />;
}

'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import maplibregl from 'maplibre-gl';
import MapboxDraw from '@mapbox/mapbox-gl-draw';

interface Target {
  id: string;
  name: string;
  lat: number;
  lon: number;
  hotspot_index: number;
  source: string;
  legal_ok: boolean;
  scores?: any;
}

interface MapProps {
  targets: Target[];
  onTargetClick: (target: Target) => void;
  onBboxDraw: (bbox: [number, number, number, number]) => void;
}

export default function Map({ targets, onTargetClick, onBboxDraw }: MapProps) {
  const mapContainer = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);
  const [draw, setDraw] = useState<MapboxDraw | null>(null);

  useEffect(() => {
    if (map.current || !mapContainer.current) return;

    // Initialize map
    map.current = new maplibregl.Map({
      container: mapContainer.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: 'raster',
            tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
            tileSize: 256,
            attribution: '© OpenStreetMap Contributors',
            maxzoom: 19,
          },
          terrain: {
            type: 'raster',
            tiles: [
              'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}'
            ],
            tileSize: 256,
            maxzoom: 19,
          },
        },
        layers: [
          {
            id: 'terrain',
            type: 'raster',
            source: 'terrain',
            minzoom: 0,
            maxzoom: 22,
          },
        ],
        glyphs: 'https://fonts.openmaptiles.org/{fontstack}/{range}.pbf',
      },
      center: [-120.5, 38.5], // Central California
      zoom: 7,
    });

    // Add navigation controls
    map.current.addControl(new maplibregl.NavigationControl(), 'top-right');

    // Add drawing controls
    const drawInstance = new MapboxDraw({
      displayControlsDefault: false,
      controls: {
        polygon: true,
        trash: true,
      },
      defaultMode: 'simple_select',
    });

    map.current.addControl(drawInstance, 'top-left');
    setDraw(drawInstance);

    // Handle draw events
    map.current.on('draw.create', (e) => {
      const feature = e.features[0];
      if (feature.geometry.type === 'Polygon') {
        const coords = feature.geometry.coordinates[0];
        const lngs = coords.map((c: number[]) => c[0]);
        const lats = coords.map((c: number[]) => c[1]);
        const bbox: [number, number, number, number] = [
          Math.min(...lngs),
          Math.min(...lats),
          Math.max(...lngs),
          Math.max(...lats),
        ];
        onBboxDraw(bbox);
        // Clear the drawn polygon
        drawInstance.deleteAll();
      }
    });

    return () => {
      map.current?.remove();
    };
  }, [onBboxDraw]);

  // Update targets on map
  useEffect(() => {
    if (!map.current) return;

    // Clear existing markers
    markers.current.forEach(marker => marker.remove());
    markers.current = [];

    // Add new markers
    targets.forEach(target => {
      // Create marker element
      const el = document.createElement('div');
      el.className = 'hotspot-marker';

      // Style based on hotspot index
      if (target.hotspot_index >= 70) {
        el.className += ' hotspot-marker-high';
      } else if (target.hotspot_index >= 40) {
        el.className += ' hotspot-marker-medium';
      } else {
        el.className += ' hotspot-marker-low';
      }

      // Legal status indicator
      if (!target.legal_ok) {
        el.style.opacity = '0.5';
      }

      el.innerText = Math.round(target.hotspot_index).toString();

      // Create marker
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([target.lon, target.lat])
        .addTo(map.current!);

      // Add click handler
      el.addEventListener('click', () => {
        onTargetClick(target);
      });

      markers.current.push(marker);
    });
  }, [targets, onTargetClick]);

  return (
    <div ref={mapContainer} className="w-full h-full" />
  );
}
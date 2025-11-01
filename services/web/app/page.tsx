
'use client';

import { useState, useCallback, useEffect } from 'react';
import dynamic from 'next/dynamic';
import axios from 'axios';
import toast, { Toaster } from 'react-hot-toast';
import {
  MagnifyingGlassIcon,
  MapIcon,
  AdjustmentsHorizontalIcon,
  ArrowDownTrayIcon,
} from '@heroicons/react/24/outline';

// Dynamically import Map to avoid SSR issues
const Map = dynamic(() => import('../components/Map'), { ssr: false });
import TargetDrawer from '../components/TargetDrawer';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Target {
  id: string;
  name: string;
  lat: number;
  lon: number;
  hotspot_index: number;
  source: string;
  legal_ok: boolean;
  legal_notes?: string;
  nearest_gauge?: string;
  best_window?: string;
  scores?: any;
}

export default function Home() {
  const [targets, setTargets] = useState<Target[]>([]);
  const [selectedTarget, setSelectedTarget] = useState<Target | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [filters, setFilters] = useState({
    minIndex: 0,
    legalOnly: false,
    useLidar: true,
    useMrds: true,
  });

  // Fetch initial targets
  useEffect(() => {
    fetchTargets();
  }, []);

  const fetchTargets = async (bbox?: string) => {
    try {
      const params = new URLSearchParams();
      if (bbox) params.append('bbox', bbox);
      params.append('min_index', filters.minIndex.toString());
      if (filters.legalOnly) params.append('legal_only', 'true');

      const response = await axios.get(`${API_URL}/api/targets?${params}`);
      setTargets(response.data.targets || []);
    } catch (error) {
      toast.error('Failed to fetch targets');
      console.error(error);
    }
  };

  const handleBboxDraw = useCallback(async (bbox: [number, number, number, number]) => {
    setLoading(true);
    toast.loading('Generating targets...', { id: 'generate' });

    try {
      // Generate new targets
      await axios.post(`${API_URL}/api/targets/generate`, {
        bbox: bbox.join(','),
        use_lidar: filters.useLidar,
        use_mrds: filters.useMrds,
        min_index: filters.minIndex,
      });

      // Fetch updated targets
      await fetchTargets(bbox.join(','));

      toast.success('Targets generated successfully!', { id: 'generate' });
    } catch (error) {
      toast.error('Failed to generate targets', { id: 'generate' });
      console.error(error);
    } finally {
      setLoading(false);
    }
  }, [filters]);

  const handleTargetClick = useCallback((target: Target) => {
    setSelectedTarget(target);
    setDrawerOpen(true);
  }, []);

  const handleExport = async (target: Target) => {
    try {
      const response = await axios.post(
        `${API_URL}/api/export`,
        { ids: [target.id], format: 'geojson' },
        { responseType: 'blob' }
      );

      // Download file
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `target_${target.id}.geojson`);
      document.body.appendChild(link);
      link.click();
      link.remove();

      toast.success('Target exported successfully!');
    } catch (error) {
      toast.error('Failed to export target');
      console.error(error);
    }
  };

  const handleBulkExport = async (format: string) => {
    if (targets.length === 0) {
      toast.error('No targets to export');
      return;
    }

    try {
      const targetIds = targets.map(t => t.id);
      const response = await axios.post(
        `${API_URL}/api/export`,
        { ids: targetIds, format },
        { responseType: 'blob' }
      );

      // Download file
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `sentinel_targets.${format}`);
      document.body.appendChild(link);
      link.click();
      link.remove();

      toast.success(`Exported ${targets.length} targets as ${format.toUpperCase()}`);
    } catch (error) {
      toast.error('Failed to export targets');
      console.error(error);
    }
  };

  return (
    <div className="h-screen flex flex-col">
      <Toaster position="top-right" />

      {/* Header */}
      <header className="bg-white shadow-sm border-b">
        <div className="px-4 py-3 flex items-center justify-between">
          <div className="flex items-center space-x-4">
            <h1 className="text-2xl font-bold text-sentinel-blue flex items-center">
              <MapIcon className="h-8 w-8 mr-2" />
              Sentinel Prospecting
            </h1>
            <span className="text-sm text-gray-500">
              Powered by sentinelpeaksolutions.com
            </span>
          </div>

          <div className="flex items-center space-x-4">
            {/* Filters */}
            <div className="flex items-center space-x-2">
              <label className="text-sm text-gray-700">Min Index:</label>
              <input
                type="number"
                min="0"
                max="100"
                value={filters.minIndex}
                onChange={(e) =>
                  setFilters({ ...filters, minIndex: parseInt(e.target.value) || 0 })
                }
                className="w-16 px-2 py-1 border rounded"
              />
            </div>

            <label className="flex items-center space-x-2">
              <input
                type="checkbox"
                checked={filters.legalOnly}
                onChange={(e) => setFilters({ ...filters, legalOnly: e.target.checked })}
                className="rounded"
              />
              <span className="text-sm text-gray-700">Legal Only</span>
            </label>

            <label className="flex items-center space-x-2">
              <input
                type="checkbox"
                checked={filters.useLidar}
                onChange={(e) => setFilters({ ...filters, useLidar: e.target.checked })}
                className="rounded"
              />
              <span className="text-sm text-gray-700">LIDAR</span>
            </label>

            <label className="flex items-center space-x-2">
              <input
                type="checkbox"
                checked={filters.useMrds}
                onChange={(e) => setFilters({ ...filters, useMrds: e.target.checked })}
                className="rounded"
              />
              <span className="text-sm text-gray-700">MRDS</span>
            </label>

            {/* Export Menu */}
            <div className="relative group">
              <button className="flex items-center space-x-2 px-3 py-1 bg-gray-100 rounded hover:bg-gray-200">
                <ArrowDownTrayIcon className="h-4 w-4" />
                <span className="text-sm">Export</span>
              </button>
              <div className="absolute right-0 mt-2 w-48 bg-white rounded-md shadow-lg hidden group-hover:block z-10">
                <button
                  onClick={() => handleBulkExport('geojson')}
                  className="block w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Export as GeoJSON
                </button>
                <button
                  onClick={() => handleBulkExport('gpx')}
                  className="block w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Export as GPX
                </button>
                <button
                  onClick={() => handleBulkExport('kml')}
                  className="block w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Export as KML
                </button>
                <button
                  onClick={() => handleBulkExport('pdf')}
                  className="block w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Export as PDF
                </button>
              </div>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 flex">
        {/* Map */}
        <div className="flex-1 relative">
          <Map
            targets={targets}
            onTargetClick={handleTargetClick}
            onBboxDraw={handleBboxDraw}
          />

          {/* Map Instructions */}
          <div className="absolute bottom-4 left-4 bg-white p-3 rounded-lg shadow-md max-w-xs">
            <p className="text-sm text-gray-700">
              <span className="font-semibold">Draw a box</span> on the map to generate targets
            </p>
            <p className="text-xs text-gray-500 mt-1">
              {targets.length} targets loaded
            </p>
          </div>

          {/* Legend */}
          <div className="absolute top-4 left-4 bg-white p-3 rounded-lg shadow-md">
            <h3 className="text-sm font-semibold mb-2">Hotspot Index</h3>
            <div className="space-y-1">
              <div className="flex items-center">
                <div className="w-4 h-4 bg-red-500 rounded-full mr-2"></div>
                <span className="text-xs">70-100 (High)</span>
              </div>
              <div className="flex items-center">
                <div className="w-4 h-4 bg-yellow-500 rounded-full mr-2"></div>
                <span className="text-xs">40-70 (Medium)</span>
              </div>
              <div className="flex items-center">
                <div className="w-4 h-4 bg-green-500 rounded-full mr-2"></div>
                <span className="text-xs">0-40 (Low)</span>
              </div>
            </div>
          </div>
        </div>

        {/* Target List (Optional Right Panel) */}
        {targets.length > 0 && (
          <div className="w-80 bg-white border-l overflow-y-auto">
            <div className="p-4 border-b">
              <h2 className="font-semibold">Targets ({targets.length})</h2>
            </div>
            <div className="divide-y">
              {targets
                .sort((a, b) => b.hotspot_index - a.hotspot_index)
                .map((target) => (
                  <button
                    key={target.id}
                    onClick={() => handleTargetClick(target)}
                    className="w-full p-3 text-left hover:bg-gray-50 transition"
                  >
                    <div className="flex justify-between items-center">
                      <div>
                        <p className="text-sm font-medium">
                          {target.name || `Target ${target.id.slice(0, 8)}`}
                        </p>
                        <p className="text-xs text-gray-500">
                          {target.lat.toFixed(4)}, {target.lon.toFixed(4)}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-lg font-bold text-sentinel-blue">
                          {Math.round(target.hotspot_index)}
                        </p>
                        {!target.legal_ok && (
                          <span className="text-xs text-red-600">Legal Issue</span>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
            </div>
          </div>
        )}
      </div>

      {/* Target Drawer */}
      <TargetDrawer
        target={selectedTarget}
        isOpen={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onExport={handleExport}
      />
    </div>
  );
}

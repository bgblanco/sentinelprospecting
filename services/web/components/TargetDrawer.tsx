'use client';

import { Fragment } from 'react';
import { Dialog, Transition } from '@headlessui/react';
import { XMarkIcon } from '@heroicons/react/24/outline';
import { format } from 'date-fns';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';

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
  scores?: {
    flow_window: number;
    confluence_bonus: number;
    inside_bend: number;
    lidar_bare_bar: number;
    historic_density: number;
    access_penalty: number;
    legal_risk: number;
  };
}

interface TargetDrawerProps {
  target: Target | null;
  isOpen: boolean;
  onClose: () => void;
  onExport: (target: Target) => void;
}

export default function TargetDrawer({ target, isOpen, onClose, onExport }: TargetDrawerProps) {
  if (!target) return null;

  // Prepare chart data
  const scoreData = target.scores ? [
    { name: 'Flow', value: target.scores.flow_window * 100, fill: '#3b82f6' },
    { name: 'Confluence', value: target.scores.confluence_bonus * 100, fill: '#10b981' },
    { name: 'Bend', value: target.scores.inside_bend * 100, fill: '#f59e0b' },
    { name: 'LIDAR', value: target.scores.lidar_bare_bar * 100, fill: '#8b5cf6' },
    { name: 'Historic', value: target.scores.historic_density * 100, fill: '#ec4899' },
  ] : [];

  const penaltyData = target.scores ? [
    { name: 'Access', value: target.scores.access_penalty * 100, fill: '#ef4444' },
    { name: 'Legal', value: target.scores.legal_risk * 100, fill: '#dc2626' },
  ] : [];

  return (
    <Transition.Root show={isOpen} as={Fragment}>
      <Dialog as="div" className="relative z-50" onClose={onClose}>
        <Transition.Child
          as={Fragment}
          enter="ease-in-out duration-300"
          enterFrom="opacity-0"
          enterTo="opacity-100"
          leave="ease-in-out duration-300"
          leaveFrom="opacity-100"
          leaveTo="opacity-0"
        >
          <div className="fixed inset-0 bg-gray-500 bg-opacity-75 transition-opacity" />
        </Transition.Child>

        <div className="fixed inset-0 overflow-hidden">
          <div className="absolute inset-0 overflow-hidden">
            <div className="pointer-events-none fixed inset-y-0 right-0 flex max-w-full pl-10">
              <Transition.Child
                as={Fragment}
                enter="transform transition ease-in-out duration-300"
                enterFrom="translate-x-full"
                enterTo="translate-x-0"
                leave="transform transition ease-in-out duration-300"
                leaveFrom="translate-x-0"
                leaveTo="translate-x-full"
              >
                <Dialog.Panel className="pointer-events-auto relative w-screen max-w-md">
                  <div className="flex h-full flex-col overflow-y-scroll bg-white shadow-xl">
                    <div className="bg-sentinel-blue px-6 py-4">
                      <div className="flex items-center justify-between">
                        <Dialog.Title className="text-lg font-semibold text-white">
                          Target Details
                        </Dialog.Title>
                        <button
                          type="button"
                          className="rounded-md text-white hover:text-gray-200"
                          onClick={onClose}
                        >
                          <XMarkIcon className="h-6 w-6" />
                        </button>
                      </div>
                    </div>

                    <div className="flex-1 px-6 py-4">
                      {/* Header */}
                      <div className="mb-6">
                        <h3 className="text-xl font-bold text-gray-900">
                          {target.name || `Target ${target.id.slice(0, 8)}`}
                        </h3>
                        <p className="text-sm text-gray-500">
                          {target.lat.toFixed(5)}, {target.lon.toFixed(5)}
                        </p>
                      </div>

                      {/* Hotspot Index */}
                      <div className="mb-6">
                        <div className="flex items-center justify-between mb-2">
                          <span className="text-sm font-medium text-gray-700">Hotspot Index</span>
                          <span className="text-2xl font-bold text-sentinel-blue">
                            {Math.round(target.hotspot_index)}
                          </span>
                        </div>
                        <div className="w-full bg-gray-200 rounded-full h-3">
                          <div
                            className={`h-3 rounded-full ${
                              target.hotspot_index >= 70
                                ? 'bg-red-500'
                                : target.hotspot_index >= 40
                                ? 'bg-yellow-500'
                                : 'bg-green-500'
                            }`}
                            style={{ width: `${target.hotspot_index}%` }}
                          />
                        </div>
                      </div>

                      {/* Legal Status */}
                      <div className="mb-6 p-3 rounded-lg bg-gray-50">
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-medium text-gray-700">Legal Status</span>
                          <span
                            className={`px-2 py-1 text-xs font-semibold rounded ${
                              target.legal_ok
                                ? 'bg-green-100 text-green-800'
                                : 'bg-red-100 text-red-800'
                            }`}
                          >
                            {target.legal_ok ? 'OK' : 'CHECK'}
                          </span>
                        </div>
                        {target.legal_notes && (
                          <p className="mt-2 text-xs text-gray-600">{target.legal_notes}</p>
                        )}
                      </div>

                      {/* Best Window */}
                      {target.best_window && (
                        <div className="mb-6 p-3 rounded-lg bg-blue-50">
                          <span className="text-sm font-medium text-gray-700">Best Visit Window</span>
                          <p className="mt-1 text-sm text-gray-900">{target.best_window}</p>
                          {target.nearest_gauge && (
                            <p className="mt-1 text-xs text-gray-600">
                              Gauge: {target.nearest_gauge}
                            </p>
                          )}
                        </div>
                      )}

                      {/* Score Breakdown */}
                      {scoreData.length > 0 && (
                        <div className="mb-6">
                          <h4 className="text-sm font-medium text-gray-700 mb-3">
                            Positive Factors
                          </h4>
                          <ResponsiveContainer width="100%" height={150}>
                            <BarChart data={scoreData}>
                              <XAxis dataKey="name" />
                              <YAxis />
                              <Tooltip />
                              <Bar dataKey="value" />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      )}

                      {penaltyData.length > 0 && (
                        <div className="mb-6">
                          <h4 className="text-sm font-medium text-gray-700 mb-3">Penalties</h4>
                          <ResponsiveContainer width="100%" height={80}>
                            <BarChart data={penaltyData}>
                              <XAxis dataKey="name" />
                              <YAxis />
                              <Tooltip />
                              <Bar dataKey="value" />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      )}

                      {/* Actions */}
                      <div className="flex gap-3">
                        <button
                          onClick={() => onExport(target)}
                          className="flex-1 bg-sentinel-blue text-white px-4 py-2 rounded-lg hover:bg-blue-700 transition"
                        >
                          Export
                        </button>
                        <button
                          onClick={() => {
                            window.open(
                              `https://www.google.com/maps?q=${target.lat},${target.lon}`,
                              '_blank'
                            );
                          }}
                          className="flex-1 bg-gray-600 text-white px-4 py-2 rounded-lg hover:bg-gray-700 transition"
                        >
                          Open in Maps
                        </button>
                      </div>
                    </div>
                  </div>
                </Dialog.Panel>
              </Transition.Child>
            </div>
          </div>
        </div>
      </Dialog>
    </Transition.Root>
  );
}
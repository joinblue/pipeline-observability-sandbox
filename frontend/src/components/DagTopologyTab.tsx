import React, { useMemo, useState } from 'react';
import ReactFlow, {
  Background,
  Controls,
  Edge,
  MarkerType,
  Node,
} from 'reactflow';
import 'reactflow/dist/style.css';
import { AuditLog, DagEdgeSpec, DagNodeSpec } from '../types';

interface Props {
  nodes: DagNodeSpec[];
  edges: DagEdgeSpec[];
  auditLogs: AuditLog[];
}

const LAYER_COLORS: Record<DagNodeSpec['layer'], string> = {
  DATA_PORT: '#06B6D4',
  TRANSFORM: '#F59E0B',
  COMPUTE: '#38BDF8',
  SERVING: '#10B981',
};

export const DagTopologyTab: React.FC<Props> = ({ nodes, edges, auditLogs }) => {
  const [selectedId, setSelectedId] = useState<string>(nodes[0]?.id ?? 'port_mi_index');

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedId) ?? nodes[0],
    [nodes, selectedId]
  );

  const nodeAnomalies = useMemo(() => {
    if (!selectedNode) return [];
    const set = new Set(selectedNode.anomaly_ids);
    return auditLogs.filter((l) => set.has(l.event_id));
  }, [selectedNode, auditLogs]);

  const rfNodes: Node[] = useMemo(
    () =>
      nodes.map((n) => {
        const accent = LAYER_COLORS[n.layer];
        const isSelected = n.id === selectedId;
        return {
          id: n.id,
          position: n.position,
          data: {
            label: (
              <div className="text-left px-2 py-1">
                <div className="flex items-center justify-between gap-2 text-[10px] font-mono uppercase tracking-wider text-slate-400">
                  <span style={{ color: accent }}>{n.layer}</span>
                  {n.anomaly_ids.length > 0 && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40">
                      {n.anomaly_ids.length} Events
                    </span>
                  )}
                </div>
                <div className="text-xs font-semibold text-slate-100 mt-1">{n.label}</div>
                <div className="text-[10px] font-mono text-slate-400 truncate max-w-[200px] mt-0.5">
                  {n.storage_path}
                </div>
              </div>
            ),
          },
          style: {
            width: 245,
            background: '#111827',
            border: isSelected ? `2px solid ${accent}` : '1px solid #1F2937',
            boxShadow: isSelected ? `0 0 18px ${accent}33` : 'none',
            color: '#E2E8F0',
          },
        };
      }),
    [nodes, selectedId]
  );

  const rfEdges: Edge[] = useMemo(
    () =>
      edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label,
        animated: true,
        style: { stroke: e.id === 'e7' ? '#F59E0B' : '#06B6D4', strokeWidth: 1.8 },
        labelStyle: { fill: '#94A3B8', fontSize: 10, fontFamily: 'monospace' },
        labelBgStyle: { fill: '#0B0F17', fillOpacity: 0.85 },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: e.id === 'e7' ? '#F59E0B' : '#06B6D4',
        },
      })),
    [edges]
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-8 h-[560px] rounded-xl border border-slate-800 bg-[#0E1420] overflow-hidden">
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          fitView
          onNodeClick={(_, node) => setSelectedId(node.id)}
        >
          <Background color="#1E293B" gap={20} />
          <Controls />
        </ReactFlow>
      </div>

      <aside className="lg:col-span-4 rounded-xl border border-slate-800 bg-[#111827] p-4 flex flex-col gap-4 max-h-[560px] overflow-y-auto">
        {selectedNode && (
          <>
            <div className="border-b border-slate-800 pb-3">
              <div className="text-[11px] font-mono text-cyan-400 uppercase tracking-wider">
                {selectedNode.layer} · {selectedNode.status}
              </div>
              <h3 className="text-base font-semibold text-white mt-1">{selectedNode.label}</h3>
              <p className="text-xs font-mono text-amber-300 mt-1 break-all">
                {selectedNode.storage_path}
              </p>
              <p className="text-xs text-slate-400 mt-2">
                <span className="text-slate-200 font-medium">Partition:</span>{' '}
                {selectedNode.partition_strategy}
              </p>
              <p className="text-xs text-slate-400 mt-1">
                <span className="text-slate-200 font-medium">SLA:</span> {selectedNode.sla}
              </p>
            </div>

            <div>
              <h4 className="text-xs font-mono uppercase tracking-wider text-slate-400 mb-2">
                Parquet Schema Contract ({selectedNode.schema.length} Columns)
              </h4>
              <div className="rounded-lg border border-slate-800 overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900/80 text-slate-400 font-mono">
                    <tr>
                      <th className="px-2.5 py-1.5">Column</th>
                      <th className="px-2.5 py-1.5">Type</th>
                      <th className="px-2.5 py-1.5">Contract</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {selectedNode.schema.map((col) => (
                      <tr key={col.name} className="hover:bg-slate-800/40">
                        <td className="px-2.5 py-1.5 font-mono text-cyan-300">{col.name}</td>
                        <td className="px-2.5 py-1.5 font-mono text-amber-300">{col.type}</td>
                        <td className="px-2.5 py-1.5 text-slate-400">{col.desc}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h4 className="text-xs font-mono uppercase tracking-wider text-slate-400 mb-2">
                Intercepted Boundary Anomalies ({nodeAnomalies.length})
              </h4>
              {nodeAnomalies.length === 0 ? (
                <div className="text-xs text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 rounded-lg p-2.5">
                  Zero schema or runtime anomalies intercepted on this port.
                </div>
              ) : (
                <div className="space-y-2">
                  {nodeAnomalies.map((a) => (
                    <div
                      key={a.event_id}
                      className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between font-mono">
                        <span className="text-amber-300 font-semibold">
                          Day {a.day_index} · {a.symbol}
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-cyan-300">
                          {a.event_type}
                        </span>
                      </div>
                      <div className="text-slate-300 font-mono text-[11px] mt-1">
                        {a.metric_observed}
                      </div>
                      <div className="text-slate-400 mt-1">{a.action_taken}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </aside>
    </div>
  );
};

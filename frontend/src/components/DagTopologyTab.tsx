import React, { useEffect, useMemo, useState } from 'react';
import ReactFlow, {
  Background,
  Controls,
  Edge,
  MarkerType,
  Node,
  Position,
  ReactFlowProvider,
  useReactFlow,
} from 'reactflow';
import 'reactflow/dist/style.css';
import { AuditLog, DagEdgeSpec, DagNodeLayer, DagNodeSpec } from '../types';

interface Props {
  nodes: DagNodeSpec[];
  edges: DagEdgeSpec[];
  auditLogs: AuditLog[];
  recordsByPort?: Record<string, number>;
}

const LAYER_COLORS: Record<DagNodeLayer, string> = {
  DATA_PORT: '#68b5b0',
  TRANSFORM: '#d99f4e',
  FORENSICS: '#d67c49',
  COMPUTE: '#5b9bd5',
  RISK_CONTROL: '#e8b45a',
  SERVING: '#56ad96',
};

const SEVERITY_BADGE: Record<AuditLog['severity'], string> = {
  INFO: 'bg-info-blue/15 text-info-blue border-info-blue/40',
  WARNING: 'bg-warn-gold/15 text-gold-bright border-gold-warm/45',
  ALERT: 'bg-danger-red/15 text-danger-red border-danger-red/45',
};

interface CanvasProps {
  rfNodes: Node[];
  rfEdges: Edge[];
  onSelect: (id: string) => void;
}

const DagCanvas: React.FC<CanvasProps> = ({ rfNodes, rfEdges, onSelect }) => {
  const { fitView } = useReactFlow();

  useEffect(() => {
    const runFit = () => {
      fitView({ padding: 0.14, duration: 220 });
    };
    const timer = window.setTimeout(runFit, 40);
    window.addEventListener('resize', runFit);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('resize', runFit);
    };
  }, [fitView, rfNodes.length]);

  return (
    <ReactFlow
      nodes={rfNodes}
      edges={rfEdges}
      fitView
      fitViewOptions={{ padding: 0.14 }}
      minZoom={0.35}
      maxZoom={1.5}
      onNodeClick={(_, node) => onSelect(node.id)}
    >
      <Background color="#463f35" gap={24} size={1} />
      <Controls showInteractive={false} />
    </ReactFlow>
  );
};

export const DagTopologyTab: React.FC<Props> = ({ nodes, edges, auditLogs, recordsByPort }) => {
  const [selectedId, setSelectedId] = useState<string>(nodes[0]?.id ?? 'port_mi_index');

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedId) ?? nodes[0],
    [nodes, selectedId]
  );

  const nodeAnomalies = useMemo(() => {
    if (!selectedNode) return [];
    const idSet = new Set(selectedNode.anomaly_ids);
    return auditLogs.filter((log) => idSet.has(log.event_id));
  }, [selectedNode, auditLogs]);

  const nodeCorpActions = useMemo(() => {
    if (!selectedNode) return [];
    const idSet = new Set(selectedNode.corporate_action_ids ?? []);
    return auditLogs.filter((log) => idSet.has(log.event_id));
  }, [selectedNode, auditLogs]);

  const rfNodes: Node[] = useMemo(
    () =>
      nodes.map((n) => {
        const accent = LAYER_COLORS[n.layer] ?? '#d99f4e';
        const isSelected = n.id === selectedId;
        const corpCount = n.corporate_action_ids?.length ?? 0;
        return {
          id: n.id,
          position: n.position,
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
          data: {
            label: (
              <div className="text-left px-2 py-1">
                <div className="flex items-center justify-between gap-1.5 text-[10px] font-mono uppercase tracking-wider text-parchment-muted">
                  <span style={{ color: accent }}>{n.layer}</span>
                  <div className="flex items-center gap-1">
                    {n.anomaly_ids.length > 0 && (
                      <span className="px-1.5 py-0.5 rounded bg-warn-gold/15 text-gold-bright border border-gold-warm/45">
                        {n.anomaly_ids.length} Anom
                      </span>
                    )}
                    {corpCount > 0 && (
                      <span className="px-1.5 py-0.5 rounded bg-patina/20 text-patina-bright border border-patina-bright/40">
                        {corpCount} Corp
                      </span>
                    )}
                  </div>
                </div>
                <div className="text-xs font-semibold text-parchment mt-1 leading-snug">
                  {n.label}
                </div>
                <div className="text-[10px] font-mono text-parchment-muted truncate max-w-[208px] mt-0.5">
                  {n.storage_path}
                </div>
              </div>
            ),
          },
          style: {
            width: 248,
            background: isSelected ? '#2f2b25' : '#25221e',
            border: isSelected ? `2px solid ${accent}` : '1px solid #463f35',
            borderTop: `2px solid ${accent}`,
            boxShadow: isSelected
              ? `0 0 20px ${accent}38, 0 4px 14px rgba(0,0,0,0.45)`
              : '0 2px 8px rgba(0,0,0,0.35)',
            color: '#f2eadf',
          },
        };
      }),
    [nodes, selectedId]
  );

  const rfEdges: Edge[] = useMemo(
    () =>
      edges.map((e) => {
        const isAuditEdge = e.id === 'e11' || e.id === 'e10';
        const strokeColor = isAuditEdge ? '#d99f4e' : '#4d8f8b';
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          type: 'smoothstep',
          label: e.label,
          animated: isAuditEdge,
          style: { stroke: strokeColor, strokeWidth: isAuditEdge ? 2.1 : 1.7 },
          labelStyle: {
            fill: isAuditEdge ? '#f3c878' : '#f2eadf',
            fontSize: 10,
            fontFamily: 'JetBrains Mono, monospace',
          },
          labelBgStyle: {
            fill: '#161412',
            fillOpacity: 0.92,
            stroke: '#463f35',
            strokeWidth: 1,
          },
          labelBgPadding: [6, 3],
          labelBgBorderRadius: 4,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: strokeColor,
          },
        };
      }),
    [edges]
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-8 h-[600px] rounded-xl netark-section-card netark-flow-canvas overflow-hidden">
        <ReactFlowProvider>
          <DagCanvas rfNodes={rfNodes} rfEdges={rfEdges} onSelect={setSelectedId} />
        </ReactFlowProvider>
      </div>

      <aside className="lg:col-span-4 rounded-xl netark-section-card p-4 flex flex-col gap-4 max-h-[600px] overflow-y-auto">
        {selectedNode && (
          <>
            <div className="border-b border-rock-border pb-3 space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-[11px] font-mono uppercase tracking-wider">
                <span style={{ color: LAYER_COLORS[selectedNode.layer] ?? '#f3c878' }}>
                  {selectedNode.layer} · {selectedNode.status}
                </span>
                <div className="flex items-center gap-1.5">
                  {recordsByPort && selectedNode.id in recordsByPort && (
                    <span className="px-1.5 py-0.5 rounded bg-patina/20 text-patina-bright border border-patina-bright/40 text-[10px]">
                      {recordsByPort[selectedNode.id].toLocaleString()} rows
                    </span>
                  )}
                  <span className="px-1.5 py-0.5 rounded bg-rock-code border border-rock-border text-parchment-muted text-[10px]">
                    {selectedNode.telemetry_mode}
                  </span>
                </div>
              </div>
              <h3 className="text-base font-serif font-semibold text-parchment">
                {selectedNode.label}
              </h3>
              <p className="text-xs font-mono text-gold-bright bg-rock-code border border-rock-border rounded px-2 py-1 whitespace-nowrap overflow-x-auto">
                {selectedNode.storage_path}
              </p>
              <p className="text-xs text-parchment-muted pt-1">
                <span className="text-parchment font-medium">Partition:</span>{' '}
                {selectedNode.partition_strategy}
              </p>
              <p className="text-xs text-parchment-muted">
                <span className="text-parchment font-medium">SLA:</span> {selectedNode.sla}
              </p>
            </div>

            <div>
              <h4 className="text-xs font-mono uppercase tracking-wider text-parchment-muted mb-2">
                Parquet Schema Contract ({selectedNode.schema.length} Columns)
              </h4>
              <div className="rounded-lg border border-rock-border overflow-hidden bg-rock-code">
                <table className="w-full text-left text-xs">
                  <thead className="bg-rock-card text-parchment-muted font-mono">
                    <tr>
                      <th className="px-2.5 py-1.5">Column</th>
                      <th className="px-2.5 py-1.5">Type</th>
                      <th className="px-2.5 py-1.5">Contract</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rock-border/70">
                    {selectedNode.schema.map((col) => (
                      <tr key={col.name} className="hover:bg-rock-hover/50">
                        <td className="px-2.5 py-1.5 font-mono text-patina-bright">{col.name}</td>
                        <td className="px-2.5 py-1.5 font-mono text-gold-bright">
                          {col.type}
                          {col.nullable ? '?' : ''}
                        </td>
                        <td className="px-2.5 py-1.5 text-parchment-muted">{col.desc}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {nodeCorpActions.length > 0 && (
              <div>
                <h4 className="text-xs font-mono uppercase tracking-wider text-patina-bright mb-2">
                  Scheduled Corporate Actions ({nodeCorpActions.length})
                </h4>
                <div className="space-y-2">
                  {nodeCorpActions.map((c) => (
                    <div
                      key={c.event_id}
                      className="rounded-lg border border-patina-bright/35 bg-patina/10 p-2.5 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2 font-mono">
                        <span className="text-patina-bright font-semibold">
                          D{c.day_index} · {c.symbol}
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded border bg-patina/20 text-patina-bright border-patina-bright/45">
                          {c.event_type}
                        </span>
                      </div>
                      <div className="text-parchment font-mono text-[11px] break-words">
                        {c.metric_observed}
                      </div>
                      <div className="text-parchment-muted text-[11px]">{c.action_taken}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h4 className="text-xs font-mono uppercase tracking-wider text-parchment-muted mb-2">
                Intercepted Anomalies ({nodeAnomalies.length})
              </h4>
              {nodeAnomalies.length === 0 ? (
                <div className="text-xs text-verified bg-verified/10 border border-verified/35 rounded-lg p-2.5 font-mono">
                  Zero schema or runtime anomalies intercepted on this node.
                </div>
              ) : (
                <div className="space-y-2">
                  {nodeAnomalies.map((a) => (
                    <div
                      key={a.event_id}
                      className="rounded-lg border border-rock-border bg-rock-card p-2.5 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2 font-mono">
                        <span className="text-gold-bright font-semibold">
                          D{a.day_index} · {a.symbol}
                        </span>
                        <span
                          className={`text-[10px] px-1.5 py-0.5 rounded border ${
                            SEVERITY_BADGE[a.severity] ?? SEVERITY_BADGE.INFO
                          }`}
                        >
                          {a.event_type}
                        </span>
                      </div>
                      <div className="text-parchment font-mono text-[11px] break-words">
                        {a.metric_observed}
                      </div>
                      <div className="text-parchment-muted text-[11px]">{a.action_taken}</div>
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

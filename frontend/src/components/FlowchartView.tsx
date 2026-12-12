import React, { useMemo, useState } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  type Node,
  type Edge,
  type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  ArrowLeft,
  RefreshCw,
  Crosshair,
  AlertTriangle,
  Sparkles,
  Loader2,
  Minimize2,
  Maximize2,
  Search,
} from 'lucide-react';
import { useIdeStore } from '../store/useIdeStore';
import type { FlowchartNodeData, FlowchartNodeState } from '../types/api';

function stateStyle(state: FlowchartNodeState): { border: string; badgeBg: string; badgeText: string } {
  switch (state) {
    case 'RUNNING':
      return {
        border: 'border-[#10B981]',
        badgeBg: 'bg-[#10B981]/15',
        badgeText: 'text-[#10B981]',
      };
    case 'STOPPED':
      return {
        border: 'border-[#F59E0B]',
        badgeBg: 'bg-[#F59E0B]/15',
        badgeText: 'text-[#F59E0B]',
      };
    case 'WARNING':
      return {
        border: 'border-[#F59E0B]',
        badgeBg: 'bg-[#F59E0B]/15',
        badgeText: 'text-[#F59E0B]',
      };
    case 'ERROR':
      return {
        border: 'border-[#EF4444]',
        badgeBg: 'bg-[#EF4444]/15',
        badgeText: 'text-[#EF4444]',
      };
    default:
      return {
        border: 'border-[#262A33]',
        badgeBg: 'bg-[#262A33]',
        badgeText: 'text-[#9CA3AF]',
      };
  }
}

type CustomFlowNode = Node<{ payload: FlowchartNodeData; selected: boolean; collapsed: boolean }>;

const FunnyFlowNode: React.FC<NodeProps<CustomFlowNode>> = ({ data }) => {
  const n = data.payload;
  const st = stateStyle(n.state);

  return (
    <div
      className={`w-72 rounded-xl border bg-[#101010]/90 backdrop-blur-md p-3.5 shadow-xl transition-colors ${st.border} ${
        data.selected ? 'ring-1 ring-white/60' : ''
      }`}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#A0A0A0] !border-[#080808]" />

      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="font-mono text-[10px] uppercase tracking-wider text-[#707070]">
          {n.node_type} · L{n.line_start}
          {n.line_end !== n.line_start ? `-${n.line_end}` : ''}
        </span>
        <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${st.badgeBg} ${st.badgeText}`}>
          {n.state}
        </span>
      </div>

      <div className="font-mono text-xs font-semibold text-[#F2F2F2] truncate">{n.label}</div>

      <div className="mt-1.5 flex items-start gap-1.5 text-[11px] italic text-[#A0A0A0]">
        <Sparkles className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#F59E0B]" />
        <span>"{n.funny_caption}"</span>
      </div>

      {!data.collapsed && n.code_snippet && (
        <pre className="mt-2 rounded-lg bg-[#080808]/90 border border-white/[0.08] px-2.5 py-1.5 font-mono text-[10px] text-[#A0A0A0] overflow-hidden text-ellipsis whitespace-pre">
          {n.code_snippet}
        </pre>
      )}

      {n.hit_count > 0 && (
        <div className="mt-1.5 text-[10px] text-[#10B981]">
          Observed runtime hits: {n.hit_count}
        </div>
      )}

      <Handle type="source" position={Position.Bottom} className="!bg-[#F2F2F2] !border-[#080808]" />
    </div>
  );
};

interface FlowchartViewProps {
  onRefreshFlowchart: () => void;
}

export const FlowchartView: React.FC<FlowchartViewProps> = ({ onRefreshFlowchart }) => {
  const {
    flowchart,
    selectedFlowchartNode,
    setSelectedFlowchartNode,
    setView,
    jumpToCodeFromNode,
    isGeneratingFlowchart,
    files,
    activeFileId,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId);
  const [collapsed, setCollapsed] = useState(false);
  const [nodeQuery, setNodeQuery] = useState('');
  const nodeTypes = useMemo(() => ({ funnyNode: FunnyFlowNode }), []);

  const filteredNodes = useMemo(() => {
    if (!flowchart) return [];
    const q = nodeQuery.trim().toLowerCase();
    if (!q) return flowchart.nodes;
    return flowchart.nodes.filter(
      (n) =>
        n.label.toLowerCase().includes(q) ||
        n.node_type.toLowerCase().includes(q) ||
        n.state.toLowerCase().includes(q) ||
        n.funny_caption.toLowerCase().includes(q)
    );
  }, [flowchart, nodeQuery]);

  const rfNodes: CustomFlowNode[] = useMemo(() => {
    if (!flowchart) return [];
    return flowchart.nodes.map((n) => ({
      id: n.id,
      type: 'funnyNode',
      position: { x: n.position_x, y: n.position_y },
      data: { payload: n, selected: selectedFlowchartNode?.id === n.id, collapsed },
    }));
  }, [flowchart, selectedFlowchartNode, collapsed]);

  const rfEdges: Edge[] = useMemo(() => {
    if (!flowchart) return [];
    return flowchart.edges.map((e) => {
      const stroke =
        e.edge_kind === 'error'
          ? '#EF4444'
          : e.edge_kind === 'loop_back' || e.edge_kind === 'true_branch'
          ? '#F59E0B'
          : '#10B981';
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label || undefined,
        animated: e.edge_kind === 'loop_back',
        style: { stroke, strokeWidth: 2 },
        labelStyle: { fill: '#F3F4F6', fontSize: 10, fontFamily: 'monospace' },
        labelBgStyle: { fill: '#181B20', fillOpacity: 0.9 },
      };
    });
  }, [flowchart]);

  return (
    <div className="ide-fluted-bg flex h-screen flex-col text-[#F2F2F2]">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.09] bg-[#101010]/85 backdrop-blur-xl px-4 py-2.5">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setView('ide')}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-3 text-xs font-medium text-[#F2F2F2] hover:border-white/25 hover:bg-white/[0.07]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to Code</span>
          </button>

          <div>
            <div className="text-sm font-semibold text-[#F2F2F2]">
              Visual Flowchart — {activeFile?.filename}
            </div>
            <div className="text-[11px] text-[#A0A0A0]">
              Mode: <strong className="text-[#F2F2F2]">{flowchart?.representation_mode || 'STATIC_ANALYSIS'}</strong> · Revision:{' '}
              <span className="font-mono">{flowchart?.source_revision_id.slice(-10) || '—'}</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Legend */}
          <div className="hidden xl:flex items-center gap-2 text-[10px] font-medium mr-2">
            <span className="rounded-md border border-white/[0.09] bg-white/[0.025] px-2 py-0.5 text-[#A0A0A0]">BROKEN_DOWN</span>
            <span className="rounded-md border border-[#10B981]/35 bg-[#10B981]/[0.08] px-2 py-0.5 text-[#10B981]">RUNNING</span>
            <span className="rounded-md border border-[#F59E0B]/35 bg-[#F59E0B]/[0.08] px-2 py-0.5 text-[#F59E0B]">STOPPED / WARNING</span>
            <span className="rounded-md border border-[#EF4444]/35 bg-[#EF4444]/[0.08] px-2 py-0.5 text-[#EF4444]">ERROR</span>
          </div>

          <button
            onClick={() => setCollapsed((v) => !v)}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.09] bg-white/[0.03] px-2.5 text-xs font-medium text-[#F2F2F2] hover:border-white/25"
            title="Expand or collapse node code snippets"
          >
            {collapsed ? <Maximize2 className="h-3.5 w-3.5" /> : <Minimize2 className="h-3.5 w-3.5" />}
            <span>{collapsed ? 'Expand Nodes' : 'Collapse Nodes'}</span>
          </button>

          <button
            onClick={onRefreshFlowchart}
            disabled={isGeneratingFlowchart}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/25 bg-gradient-to-b from-white/[0.14] to-white/[0.05] px-3 text-xs font-semibold text-[#F2F2F2] hover:border-white/40 disabled:opacity-50"
          >
            {isGeneratingFlowchart ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            <span>Sync Flowchart</span>
          </button>
        </div>
      </header>

      {/* Stale trace warning banner */}
      {flowchart?.stale_trace_warning && (
        <div className="flex items-center gap-2 border-b border-[#F59E0B]/35 bg-[#F59E0B]/[0.07] px-4 py-1.5 text-xs text-[#F59E0B]">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>{flowchart.stale_trace_warning}</span>
        </div>
      )}

      {/* Main Graph + Node Details Drawer */}
      <div className="flex flex-1 min-h-0">
        <div className="flex-1 min-w-0 bg-[#080808]/90">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={nodeTypes}
            fitView
            onNodeClick={(_ev, node) => {
              const found = flowchart?.nodes.find((n) => n.id === node.id) || null;
              setSelectedFlowchartNode(found);
            }}
            onNodeDoubleClick={(_ev, node) => {
              const found = flowchart?.nodes.find((n) => n.id === node.id);
              if (found) jumpToCodeFromNode(found);
            }}
          >
            <Background color="#1D1D22" gap={22} />
            <Controls />
            <MiniMap
              nodeColor={(n) => {
                const st = (n.data as { payload?: FlowchartNodeData })?.payload?.state;
                if (st === 'RUNNING') return '#10B981';
                if (st === 'ERROR') return '#EF4444';
                if (st === 'STOPPED' || st === 'WARNING') return '#F59E0B';
                return '#52525B';
              }}
              maskColor="rgba(8, 8, 8, 0.78)"
            />
          </ReactFlow>
        </div>

        {/* Right Node Inspector Panel */}
        <aside className="w-80 shrink-0 border-l border-white/[0.09] bg-[#101010]/85 backdrop-blur-md p-4 flex flex-col justify-between overflow-y-auto">
          <div className="space-y-3">
            <div className="text-[11px] font-medium uppercase tracking-[0.16em] text-[#A0A0A0]">
              Node Inspector
            </div>

            <div className="relative">
              <Search className="h-3.5 w-3.5 text-[#707070] absolute left-2.5 top-2" />
              <input
                value={nodeQuery}
                onChange={(e) => setNodeQuery(e.target.value)}
                placeholder="Filter nodes by name/state..."
                className="w-full rounded-lg border border-white/[0.09] bg-[#080808]/90 pl-8 pr-2.5 py-1.5 text-xs text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
              />
            </div>

            {nodeQuery.trim() && (
              <div className="max-h-32 overflow-y-auto space-y-1 border-b border-white/[0.09] pb-2">
                {filteredNodes.map((n) => (
                  <button
                    key={n.id}
                    onClick={() => setSelectedFlowchartNode(n)}
                    className="w-full text-left rounded-md border border-white/[0.09] bg-[#080808]/80 px-2.5 py-1 text-[11px] hover:border-white/25 truncate"
                  >
                    <span className="text-[#707070] mr-1">L{n.line_start}</span>
                    <span className="font-mono text-[#F2F2F2]">{n.label}</span>
                  </button>
                ))}
                {filteredNodes.length === 0 && (
                  <div className="text-[11px] text-[#707070]">No matching nodes.</div>
                )}
              </div>
            )}

            {!selectedFlowchartNode ? (
              <div className="text-xs text-[#A0A0A0] space-y-2">
                <p>Click any flowchart node to inspect its source mapping, variables, and execution evidence.</p>
                <p>Double-click a node or click <strong>Jump to Code</strong> to highlight its exact lines in the IDE.</p>
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3 space-y-1.5">
                  <div className="font-mono font-semibold text-[#F2F2F2]">{selectedFlowchartNode.label}</div>
                  <div className="italic text-[#A0A0A0]">"{selectedFlowchartNode.funny_caption}"</div>
                </div>

                <div className="space-y-1 text-[#A0A0A0]">
                  <div>
                    <strong className="text-[#F2F2F2]">State:</strong> {selectedFlowchartNode.state}
                  </div>
                  <div>
                    <strong className="text-[#F2F2F2]">Lines:</strong> {selectedFlowchartNode.line_start} –{' '}
                    {selectedFlowchartNode.line_end}
                  </div>
                  <div>
                    <strong className="text-[#F2F2F2]">Block:</strong>{' '}
                    <span className="font-mono">{selectedFlowchartNode.block_name}</span>
                  </div>
                  <div>
                    <strong className="text-[#F2F2F2]">Evidence:</strong> {selectedFlowchartNode.evidence_source}
                  </div>
                  <div>
                    <strong className="text-[#F2F2F2]">Revision:</strong>{' '}
                    <span className="font-mono">{selectedFlowchartNode.source_revision_id.slice(-12)}</span>
                  </div>
                  {selectedFlowchartNode.variables.length > 0 && (
                    <div>
                      <strong className="text-[#F2F2F2]">Variables:</strong>{' '}
                      <span className="font-mono">{selectedFlowchartNode.variables.join(', ')}</span>
                    </div>
                  )}
                </div>

                {selectedFlowchartNode.error_message && (
                  <div className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/[0.08] p-2.5 text-[#EF4444]">
                    {selectedFlowchartNode.error_message}
                  </div>
                )}

                <pre className="rounded-lg border border-white/[0.09] bg-[#080808] p-2.5 font-mono text-[11px] text-[#F2F2F2] whitespace-pre-wrap">
                  {selectedFlowchartNode.code_snippet}
                </pre>

                <button
                  onClick={() => jumpToCodeFromNode(selectedFlowchartNode)}
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-white/25 bg-gradient-to-b from-white/[0.14] to-white/[0.05] px-3 py-2 text-xs font-semibold text-[#F2F2F2] hover:border-white/40"
                >
                  <Crosshair className="h-3.5 w-3.5" />
                  <span>Jump to Code (Line {selectedFlowchartNode.line_start})</span>
                </button>
              </div>
            )}
          </div>

          <div className="pt-4 border-t border-white/[0.09] text-[10px] text-[#707070]">
            {flowchart?.summary}
          </div>
        </aside>
      </div>
    </div>
  );
};

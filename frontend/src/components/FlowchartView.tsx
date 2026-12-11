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
      className={`w-72 rounded-md border-2 bg-[#181B20] p-3 shadow-lg transition-colors ${st.border} ${
        data.selected ? 'ring-2 ring-[#F59E0B]' : ''
      }`}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#9CA3AF] !border-[#0F1115]" />

      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="font-mono text-[10px] uppercase tracking-wider text-[#9CA3AF]">
          {n.node_type} · L{n.line_start}
          {n.line_end !== n.line_start ? `-${n.line_end}` : ''}
        </span>
        <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${st.badgeBg} ${st.badgeText}`}>
          {n.state}
        </span>
      </div>

      <div className="font-mono text-xs font-semibold text-[#F3F4F6] truncate">{n.label}</div>

      <div className="mt-1.5 flex items-start gap-1.5 text-[11px] italic text-[#F59E0B]">
        <Sparkles className="h-3.5 w-3.5 shrink-0 mt-0.5" />
        <span>"{n.funny_caption}"</span>
      </div>

      {!data.collapsed && n.code_snippet && (
        <pre className="mt-2 rounded bg-[#121212] border border-[#262A33] px-2 py-1 font-mono text-[10px] text-[#9CA3AF] overflow-hidden text-ellipsis whitespace-pre">
          {n.code_snippet}
        </pre>
      )}

      {n.hit_count > 0 && (
        <div className="mt-1.5 text-[10px] text-[#10B981]">
          Observed runtime hits: {n.hit_count}
        </div>
      )}

      <Handle type="source" position={Position.Bottom} className="!bg-[#10B981] !border-[#0F1115]" />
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
    <div className="flex h-screen flex-col bg-[#0F1115] text-[#F3F4F6]">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-[#262A33] bg-[#181B20] px-4 py-2.5">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setView('ide')}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-3 py-1.5 text-xs font-semibold text-[#F3F4F6] hover:border-[#10B981] hover:text-[#10B981]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to Code</span>
          </button>

          <div>
            <div className="text-sm font-bold text-[#F3F4F6]">
              Funny Visual Flowchart — {activeFile?.filename}
            </div>
            <div className="text-[11px] text-[#9CA3AF]">
              Mode: <strong className="text-[#10B981]">{flowchart?.representation_mode || 'STATIC_ANALYSIS'}</strong> · Revision:{' '}
              <span className="font-mono">{flowchart?.source_revision_id.slice(-10) || '—'}</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Legend */}
          <div className="hidden xl:flex items-center gap-2 text-[10px] font-semibold mr-2">
            <span className="rounded border border-[#262A33] bg-[#181B20] px-2 py-0.5 text-[#9CA3AF]">BROKEN_DOWN</span>
            <span className="rounded border border-[#10B981]/50 bg-[#10B981]/10 px-2 py-0.5 text-[#10B981]">RUNNING</span>
            <span className="rounded border border-[#F59E0B]/50 bg-[#F59E0B]/10 px-2 py-0.5 text-[#F59E0B]">STOPPED / WARNING</span>
            <span className="rounded border border-[#EF4444]/50 bg-[#EF4444]/10 px-2 py-0.5 text-[#EF4444]">ERROR</span>
          </div>

          <button
            onClick={() => setCollapsed((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#9CA3AF]"
            title="Expand or collapse node code snippets"
          >
            {collapsed ? <Maximize2 className="h-3.5 w-3.5" /> : <Minimize2 className="h-3.5 w-3.5" />}
            <span>{collapsed ? 'Expand Nodes' : 'Collapse Nodes'}</span>
          </button>

          <button
            onClick={onRefreshFlowchart}
            disabled={isGeneratingFlowchart}
            className="inline-flex items-center gap-1.5 rounded border border-[#10B981] bg-[#10B981]/15 px-3 py-1.5 text-xs font-semibold text-[#10B981] hover:bg-[#10B981]/25 disabled:opacity-50"
          >
            {isGeneratingFlowchart ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            <span>Sync Flowchart</span>
          </button>
        </div>
      </header>

      {/* Stale trace warning banner */}
      {flowchart?.stale_trace_warning && (
        <div className="flex items-center gap-2 border-b border-[#F59E0B]/40 bg-[#F59E0B]/10 px-4 py-1.5 text-xs text-[#F59E0B]">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>{flowchart.stale_trace_warning}</span>
        </div>
      )}

      {/* Main Graph + Node Details Drawer */}
      <div className="flex flex-1 min-h-0">
        <div className="flex-1 min-w-0 bg-[#0F1115]">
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
            <Background color="#262A33" gap={20} />
            <Controls />
            <MiniMap
              nodeColor={(n) => {
                const st = (n.data as { payload?: FlowchartNodeData })?.payload?.state;
                if (st === 'RUNNING') return '#10B981';
                if (st === 'ERROR') return '#EF4444';
                if (st === 'STOPPED' || st === 'WARNING') return '#F59E0B';
                return '#4B5563';
              }}
              maskColor="rgba(15, 17, 21, 0.75)"
            />
          </ReactFlow>
        </div>

        {/* Right Node Inspector Panel */}
        <aside className="w-80 shrink-0 border-l border-[#262A33] bg-[#181B20] p-4 flex flex-col justify-between overflow-y-auto">
          <div className="space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-[#9CA3AF]">
              Node Inspector
            </div>

            <div className="relative">
              <Search className="h-3.5 w-3.5 text-[#9CA3AF] absolute left-2.5 top-2" />
              <input
                value={nodeQuery}
                onChange={(e) => setNodeQuery(e.target.value)}
                placeholder="Filter nodes by name/state..."
                className="w-full rounded border border-[#262A33] bg-[#0F1115] pl-8 pr-2.5 py-1.5 text-xs text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
              />
            </div>

            {nodeQuery.trim() && (
              <div className="max-h-32 overflow-y-auto space-y-1 border-b border-[#262A33] pb-2">
                {filteredNodes.map((n) => (
                  <button
                    key={n.id}
                    onClick={() => setSelectedFlowchartNode(n)}
                    className="w-full text-left rounded border border-[#262A33] bg-[#0F1115] px-2 py-1 text-[11px] hover:border-[#10B981] truncate"
                  >
                    <span className="text-[#9CA3AF] mr-1">L{n.line_start}</span>
                    <span className="font-mono text-[#F3F4F6]">{n.label}</span>
                  </button>
                ))}
                {filteredNodes.length === 0 && (
                  <div className="text-[11px] text-[#9CA3AF]">No matching nodes.</div>
                )}
              </div>
            )}

            {!selectedFlowchartNode ? (
              <div className="text-xs text-[#9CA3AF] space-y-2">
                <p>Click any flowchart node to inspect its source mapping, variables, and execution evidence.</p>
                <p>Double-click a node or click <strong>Jump to Code</strong> to highlight its exact lines in the IDE.</p>
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 space-y-1.5">
                  <div className="font-mono font-bold text-[#F3F4F6]">{selectedFlowchartNode.label}</div>
                  <div className="italic text-[#F59E0B]">"{selectedFlowchartNode.funny_caption}"</div>
                </div>

                <div className="space-y-1 text-[#9CA3AF]">
                  <div>
                    <strong className="text-[#F3F4F6]">State:</strong> {selectedFlowchartNode.state}
                  </div>
                  <div>
                    <strong className="text-[#F3F4F6]">Lines:</strong> {selectedFlowchartNode.line_start} –{' '}
                    {selectedFlowchartNode.line_end}
                  </div>
                  <div>
                    <strong className="text-[#F3F4F6]">Block:</strong>{' '}
                    <span className="font-mono">{selectedFlowchartNode.block_name}</span>
                  </div>
                  <div>
                    <strong className="text-[#F3F4F6]">Evidence:</strong> {selectedFlowchartNode.evidence_source}
                  </div>
                  <div>
                    <strong className="text-[#F3F4F6]">Revision:</strong>{' '}
                    <span className="font-mono">{selectedFlowchartNode.source_revision_id.slice(-12)}</span>
                  </div>
                  {selectedFlowchartNode.variables.length > 0 && (
                    <div>
                      <strong className="text-[#F3F4F6]">Variables:</strong>{' '}
                      <span className="font-mono">{selectedFlowchartNode.variables.join(', ')}</span>
                    </div>
                  )}
                </div>

                {selectedFlowchartNode.error_message && (
                  <div className="rounded border border-[#EF4444]/50 bg-[#EF4444]/10 p-2 text-[#EF4444]">
                    {selectedFlowchartNode.error_message}
                  </div>
                )}

                <pre className="rounded border border-[#262A33] bg-[#121212] p-2 font-mono text-[11px] text-[#F3F4F6] whitespace-pre-wrap">
                  {selectedFlowchartNode.code_snippet}
                </pre>

                <button
                  onClick={() => jumpToCodeFromNode(selectedFlowchartNode)}
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded bg-[#10B981] px-3 py-2 text-xs font-semibold text-[#0F1115] hover:bg-[#0EA472]"
                >
                  <Crosshair className="h-3.5 w-3.5" />
                  <span>Jump to Code (Line {selectedFlowchartNode.line_start})</span>
                </button>
              </div>
            )}
          </div>

          <div className="pt-4 border-t border-[#262A33] text-[10px] text-[#9CA3AF]">
            {flowchart?.summary}
          </div>
        </aside>
      </div>
    </div>
  );
};

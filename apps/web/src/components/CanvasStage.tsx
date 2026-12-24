import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeChange,
  type NodeTypes,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";
import { portTypeGlyph, validateNodeConfig } from "../utils/irHelpers";
import { BoundaryAgentNode, ClearboxAgentNode } from "./ClearboxNodes";

const nodeTypes: NodeTypes = {
  clearboxNode: ClearboxAgentNode,
  boundaryNode: BoundaryAgentNode,
};

function CanvasInner() {
  const {
    locale,
    ir,
    catalog,
    selectedNodeId,
    highlightNodeId,
    resolvedBindings,
    ambiguousBindings,
    addNode,
    moveNode,
    deleteNode,
    selectNode,
    connectEdge,
    deleteEdge,
    loadPreset,
  } = useStudioStore();
  const m = getMessages(locale);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const prevNodeCountRef = useRef(ir.spec.nodes.length);

  // Temporary local drag coordinates so dragging stays silky smooth without spamming localStorage.
  const [dragPos, setDragPos] = useState<Record<string, { x: number; y: number }>>({});

  const catalogMap = useMemo(() => {
    const map = new Map((catalog?.nodes || []).map((n) => [n.node, n]));
    return map;
  }, [catalog]);

  const portColors = catalog?.port_colors || {};

  useEffect(() => {
    if (prevNodeCountRef.current === 0 && ir.spec.nodes.length > 0) {
      window.setTimeout(() => {
        void fitView({ padding: 0.25, duration: 200 });
      }, 60);
    }
    prevNodeCountRef.current = ir.spec.nodes.length;
  }, [ir.spec.nodes.length, fitView]);

  const nodes: Node[] = useMemo(() => {
    const inputPorts = Object.entries(ir.spec.inputs);
    const outputPorts = Object.entries(ir.spec.outputs);

    const out: Node[] = [
      {
        id: "$input",
        type: "boundaryNode",
        position: dragPos.$input ?? { x: -230, y: 20 },
        draggable: true,
        selectable: false,
        deletable: false,
        data: { kind: "input", ports: inputPorts, portColors, locale },
      },
      {
        id: "$output",
        type: "boundaryNode",
        position: dragPos.$output ?? { x: 730, y: 20 },
        draggable: true,
        selectable: false,
        deletable: false,
        data: { kind: "output", ports: outputPorts, portColors, locale },
      },
    ];

    const ambiguousIds = new Set(ambiguousBindings.map((a) => a.node_id));

    ir.spec.nodes.forEach((irNode, idx) => {
      const meta = catalogMap.get(irNode.impl);
      const errs = validateNodeConfig(irNode, meta);
      const hasError = Object.keys(errs).length > 0 || ambiguousIds.has(irNode.id);
      const pos = dragPos[irNode.id] ?? ir.layout.nodes[irNode.id] ?? { x: 240 + idx * 230, y: 120 };
      const bindInfo = resolvedBindings[irNode.id];
      out.push({
        id: irNode.id,
        type: "clearboxNode",
        position: pos,
        selected: selectedNodeId === irNode.id,
        data: {
          irNode,
          catalogNode: meta,
          portColors,
          locale,
          hasError,
          isHighlighted: highlightNodeId === irNode.id,
          bindingLabel: bindInfo ? bindInfo.logical_node : undefined,
          onDelete: deleteNode,
        },
      });
    });
    return out;
  }, [
    ir,
    dragPos,
    catalogMap,
    portColors,
    locale,
    selectedNodeId,
    highlightNodeId,
    resolvedBindings,
    ambiguousBindings,
    deleteNode,
  ]);

  const edges: Edge[] = useMemo(() => {
    return ir.spec.edges.map((e, idx) => {
      const [srcNode, srcPort] = e.from.split(".");
      const [dstNode, dstPort] = e.to.split(".");
      let ptype = "";
      if (srcNode === "$input") {
        ptype = ir.spec.inputs[srcPort] || "";
      } else {
        const sn = ir.spec.nodes.find((n) => n.id === srcNode);
        ptype = sn ? catalogMap.get(sn.impl)?.outputs[srcPort]?.type || "" : "";
      }
      const color = portColors[ptype] || "#64748b";
      return {
        id: `e-${idx}-${e.from}->${e.to}`,
        source: srcNode,
        sourceHandle: srcPort,
        target: dstNode,
        targetHandle: dstPort,
        type: "smoothstep",
        label: ptype ? portTypeGlyph(ptype) : undefined,
        ariaLabel: ptype ? `${e.from} -> ${e.to} (${ptype})` : `${e.from} -> ${e.to}`,
        style: { stroke: color, strokeWidth: 2 },
        labelStyle: { fill: color, fontWeight: 700, fontSize: 10 },
        labelBgStyle: { fill: "#ffffff", fillOpacity: 0.96, stroke: color, strokeWidth: 1 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 4,
        data: { from: e.from, to: e.to },
      };
    });
  }, [ir, catalogMap, portColors]);

  const handleNodesChange = useCallback(
    (changes: NodeChange[]) => {
      setDragPos((prev) => {
        let next = prev;
        for (const ch of changes) {
          if (ch.type === "position" && ch.position) {
            if (next === prev) next = { ...prev };
            next[ch.id] = { x: ch.position.x, y: ch.position.y };
          }
        }
        return next;
      });
    },
    []
  );

  const handleNodeDragStop = useCallback(
    (_event: unknown, node: Node) => {
      if (node.id !== "$input" && node.id !== "$output") {
        moveNode(node.id, node.position.x, node.position.y);
      }
      setDragPos((prev) => {
        if (!(node.id in prev)) return prev;
        const copy = { ...prev };
        delete copy[node.id];
        return copy;
      });
    },
    [moveNode]
  );

  const handleConnect = useCallback(
    (conn: Connection) => {
      if (!conn.source || !conn.sourceHandle || !conn.target || !conn.targetHandle) return;
      connectEdge(`${conn.source}.${conn.sourceHandle}`, `${conn.target}.${conn.targetHandle}`);
    },
    [connectEdge]
  );

  const handleEdgesDelete = useCallback(
    (removed: Edge[]) => {
      for (const edge of removed) {
        const d = edge.data as { from?: string; to?: string } | undefined;
        if (d?.from && d?.to) deleteEdge(d.from, d.to);
      }
    },
    [deleteEdge]
  );

  const handleNodesDelete = useCallback(
    (removed: Node[]) => {
      for (const node of removed) {
        if (node.id !== "$input" && node.id !== "$output") {
          deleteNode(node.id);
        }
      }
    },
    [deleteNode]
  );

  const handleDragOver = useCallback((event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }, []);

  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      const implId = event.dataTransfer.getData("application/clearbox-node");
      if (!implId) return;
      const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      addNode(implId, pos);
    },
    [screenToFlowPosition, addNode]
  );

  return (
    <main
      id="cb-canvas-main"
      tabIndex={-1}
      onDragOver={handleDragOver}
      onDrop={handleDrop}
      className="relative min-w-0 flex-1 bg-[var(--cb-bg-canvas)]"
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={handleNodesChange}
        onNodeDragStop={handleNodeDragStop}
        onNodeClick={(_e, n) => selectNode(n.id)}
        onPaneClick={() => selectNode(null)}
        onConnect={handleConnect}
        onEdgesDelete={handleEdgesDelete}
        onNodesDelete={handleNodesDelete}
        deleteKeyCode={["Backspace", "Delete"]}
        fitView
        fitViewOptions={{ padding: 0.28 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="#cfd7e3" />
        <Controls position="bottom-left" />
      </ReactFlow>

      {ir.spec.nodes.length === 0 && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
          <div className="pointer-events-auto max-w-md rounded-xl border border-[var(--cb-border)] bg-white/95 p-6 text-center shadow-sm backdrop-blur-sm">
            <h1 className="m-0 text-[18px] font-semibold text-[var(--cb-text)]">
              {m.emptyCanvasTitle}
            </h1>
            <p className="mt-2 text-[14px] text-[var(--cb-text-muted)]">{m.emptyCanvasBody}</p>
            <div className="mt-4 flex flex-col items-center gap-2">
              <button
                type="button"
                onClick={() => void loadPreset("f01")}
                className="cb-btn-transition inline-flex items-center justify-center rounded-md bg-[var(--cb-accent)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--cb-accent-hover)]"
              >
                {m.loadF01}
              </button>
              <span className="text-[12.5px] text-[var(--cb-text-muted)]">{m.emptyCanvasHint}</span>
            </div>
          </div>
        </div>
      )}

      {ir.spec.edges.length > 0 && (
        <div className="pointer-events-none absolute bottom-3 left-14 hidden rounded-md bg-white/85 px-2.5 py-1 text-[12px] text-[var(--cb-text-muted)] md:block">
          {m.deleteEdgeHint}
        </div>
      )}
    </main>
  );
}

export function CanvasStage() {
  return (
    <ReactFlowProvider>
      <CanvasInner />
    </ReactFlowProvider>
  );
}

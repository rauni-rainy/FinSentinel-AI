"use client";

import { useEffect, useState, useCallback } from "react";
import { ReactFlow, Background, Controls, Node, Edge, MarkerType } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { apiBase } from "../api";
import { TimeTravelReplay } from "./TimeTravelReplay";

interface CaseDetailsProps {
  caseId: string;
  onProcessed: () => void;
}

export function CaseDetails({ caseId, onProcessed }: CaseDetailsProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [processing, setProcessing] = useState(false);

  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setData(null);
    setError("");
    fetch(`${apiBase}/cases/${encodeURIComponent(caseId)}`, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error("Could not load this investigation.");
        return res.json();
      })
      .then((d) => {
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setError("Could not load this investigation.");
        setLoading(false);
      });
    return () => controller.abort();
  }, [caseId]);

  const handleDecision = useCallback(
    async (decision: string) => {
      if (processing || data?.thread_id !== caseId) return;
      setProcessing(true);
      try {
        const result = await fetch(`${apiBase}/cases/${encodeURIComponent(caseId)}/resume`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision }),
        });
        if (!result.ok) throw new Error("Review could not be saved.");
        onProcessed();
      } catch (err) {
        setError("Review could not be saved. Reload the case and try again.");
      } finally {
        setProcessing(false);
      }
    },
    [caseId, data, processing, onProcessed]
  );

  // Global Keyboard Listener
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Ignore if typing in an input
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;

      const key = e.key.toUpperCase();
      if (key === "A") handleDecision("APPROVE");
      if (key === "R") handleDecision("DENY");
      if (key === "E") handleDecision("ESCALATE");
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [handleDecision]);

  const [activeTab, setActiveTab] = useState<"trace" | "replay">("trace");

  if (error) return <p role="alert" className="p-6 text-amber-300">{error}</p>;
  if (loading || !data || data.thread_id !== caseId) {
    return (
      <div className="h-full w-full flex items-center justify-center text-slate-500 font-mono">
        <span className="animate-pulse mr-2">[~]</span> Loading case ledger...
      </div>
    );
  }

  // Format React Flow nodes for dark mode
  const nodes: Node[] = (data.network?.nodes || []).map((n: any) => ({
    ...n,
    style: {
      background: n.data.isRoot ? "#003366" : n.data.isFraud ? "#450a0a" : "#1e293b",
      color: "#f8fafc",
      border: `1px solid ${n.data.isFraud ? "#ef4444" : "#475569"}`,
      borderRadius: "4px",
      padding: "10px",
      fontFamily: "monospace",
      fontSize: "12px",
      width: 180,
    },
  }));

  const edges: Edge[] = (data.network?.edges || []).map((e: any) => ({
    ...e,
    style: { stroke: "#475569", strokeWidth: 2 },
    markerEnd: { type: MarkerType.ArrowClosed, color: "#475569" },
  }));

  const renderExecutionTrace = () => (
    <div className="flex flex-col h-full overflow-y-auto bg-slate-900 border-r border-slate-800">
      <div className="p-4 border-b border-slate-800 bg-slate-950 flex items-center gap-2">
        <h3 className="text-sm font-bold tracking-widest text-slate-300 uppercase">Execution Trace</h3>
      </div>
      <div className="p-6 relative">
        <div className="absolute top-6 bottom-6 left-10 w-0.5 bg-slate-800"></div>
        <div className="flex flex-col gap-8 relative z-10">
          <div className="flex gap-4">
            <div className="w-8 h-8 rounded-full bg-slate-900 border-2 border-brand-blue flex items-center justify-center text-brand-blue z-10 shadow-[0_0_10px_rgba(30,136,229,0.5)] font-mono text-xs font-bold">&gt;</div>
            <div className="pt-1">
              <h4 className="font-mono text-sm text-slate-400">FAST SCREEN</h4>
              <p className="text-slate-200 mt-1">{data.fast_screen_result || "Screen result unavailable"}</p>
              {data.activity_evidence?.status === "measured" ? (
                <details key={caseId} className="mt-2 text-sm text-slate-300">
                  <summary className="cursor-pointer text-cyan-300">
                    {data.activity_evidence.prior_count} prior {data.activity_evidence.prior_count === 1 ? "payment" : "payments"} in seven days
                  </summary>
                  <p className="my-2">From {data.activity_evidence.window_start} up to, excluding, {data.activity_evidence.window_end}.</p>
                  <div className="max-h-64 overflow-auto">
                    <table aria-label="Supporting payments" className="text-xs text-left">
                      <thead><tr><th>Payment ID</th><th>Ledger time</th><th>Amount</th></tr></thead>
                      <tbody>{data.activity_evidence.rows.map((row: {id: string; timestamp: string; amount: string | null}) => (
                        <tr key={row.id}><td className="pr-2 break-all">{row.id}</td><td className="pr-2">{row.timestamp}</td><td>{row.amount ?? "Unknown"}</td></tr>
                      ))}</tbody>
                    </table>
                  </div>
                </details>
              ) : <p className="mt-2 text-sm text-slate-400">{data.activity_evidence?.reason || "This checkpoint has no recorded activity evidence."}</p>}
            </div>
          </div>
          <div className="flex gap-4">
            <div className="w-8 h-8 rounded-full bg-slate-900 border-2 border-brand-blue flex items-center justify-center text-brand-blue z-10 shadow-[0_0_10px_rgba(30,136,229,0.5)] font-mono text-xs font-bold">&gt;</div>
            <div className="pt-1">
              <h4 className="font-mono text-sm text-slate-400">SIMILAR CASES</h4>
              <p className="text-slate-200 mt-1">{data.similar_cases?.length ?? 0} historical cases returned.</p>
            </div>
          </div>
          <div className="flex gap-4">
            <div className="w-8 h-8 rounded-full bg-slate-900 border-2 border-brand-blue flex items-center justify-center text-brand-blue z-10 shadow-[0_0_10px_rgba(30,136,229,0.5)] font-mono text-xs font-bold">&gt;</div>
            <div className="pt-1 flex-1">
              <h4 className="font-mono text-sm text-slate-400">{data.reasoning_source === "ollama" ? "OLLAMA REASONING" : data.reasoning_source === "rules" ? "RULE-BASED FINDINGS" : "INVESTIGATION NOTES"}</h4>
              <div className="mt-2 bg-slate-950 border border-slate-800 p-4 rounded text-sm text-slate-300 font-mono leading-relaxed">
                {typeof data.summary === 'object' && data.summary !== null ? (
                  <div className="flex flex-col gap-2">
                    <div className="flex items-start gap-2">
                      <span className="text-brand-blue/80 w-1/4 text-xs font-mono font-bold uppercase tracking-widest mt-0.5">Signal</span>
                      <span className="text-slate-300 w-3/4 text-sm">{data.summary.signal_magnitude}</span>
                    </div>
                    <div className="flex items-start gap-2">
                      <span className="text-brand-blue/80 w-1/4 text-xs font-mono font-bold uppercase tracking-widest mt-0.5">Context</span>
                      <span className="text-slate-300 w-3/4 text-sm">{data.summary.similar_cases_context}</span>
                    </div>
                    <div className="flex items-start gap-2">
                      <span className="text-brand-blue/80 w-1/4 text-xs font-mono font-bold uppercase tracking-widest mt-0.5">Typology</span>
                      <span className="text-slate-300 w-3/4 text-sm">{data.summary.typology_match}</span>
                    </div>
                  </div>
                ) : (
                  <p className="text-sm text-slate-300 leading-relaxed">{String(data.summary || "")}</p>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col h-full bg-slate-950 relative">
      {/* Header */}
      <div className="p-6 border-b border-slate-800 bg-slate-900/50 flex justify-between items-start">
        <div>
          <div className="flex items-center gap-3 mb-2">
            <h2 className="text-2xl font-bold font-mono tracking-wider text-slate-100 flex items-center gap-2">
              Txn: {data.transaction?.transaction_id}
            </h2>
            <span className="px-2 py-0.5 text-xs font-mono border border-slate-600 rounded text-slate-400 uppercase">
              {data.transaction?.transaction_type || 'PAYMENT'}
            </span>
            <div className="flex bg-slate-800 rounded overflow-hidden ml-4">
              <button 
                onClick={() => setActiveTab("trace")}
                className={`px-3 py-1 font-mono text-xs transition-colors ${activeTab === 'trace' ? 'bg-brand-blue text-white' : 'text-slate-400 hover:bg-slate-700'}`}
              >
                Trace
              </button>
              <button 
                onClick={() => setActiveTab("replay")}
                className={`px-3 py-1 font-mono text-xs transition-colors ${activeTab === 'replay' ? 'bg-brand-blue text-white' : 'text-slate-400 hover:bg-slate-700'}`}
              >
                Time-Travel
              </button>
            </div>
          </div>
          <p className="text-slate-400 font-mono text-sm">Account: {data.transaction?.account_id}</p>
        </div>
        <div className="text-right flex flex-col items-end">
          <div className="text-3xl font-mono font-bold text-white mb-2">
            ${data.transaction?.amount?.toLocaleString(undefined, { minimumFractionDigits: 2 })}
          </div>
          <div className="flex items-center gap-4 text-sm font-mono">
            <span className="text-slate-400">Risk: <span className={data.risk_score > 0.7 ? "text-red-400 font-bold" : "text-slate-200"}>{data.risk_score == null ? "Unscored" : Math.round(data.risk_score * 100)}</span></span>
            <span className="text-slate-600">|</span>
            <span className="text-slate-400">Heuristic: <span className="text-slate-200">{data.calibrated_confidence == null ? "Unscored" : data.calibrated_confidence.toFixed(2)}</span></span>
            <span className="text-slate-600">|</span>
            <span className="text-slate-400 flex items-center gap-2">
              Triage action
              <span className={`font-bold flex items-center gap-1 ${
                data.recommended_action === 'DENY' ? 'text-red-500' : 
                data.recommended_action === 'ESCALATE' ? 'text-amber-500' : 'text-emerald-500'
              }`}>
                {data.recommended_action}
              </span>
            </span>
          </div>
        </div>
      </div>

      <div className="flex-1 overflow-hidden flex">
        {/* Left Col: Execution Trace or Replay */}
        {activeTab === "trace" ? (
          <div className="w-1/3 min-w-[320px] max-w-md">
            {renderExecutionTrace()}
          </div>
        ) : (
          <div className="w-1/3 min-w-[320px] max-w-md overflow-hidden border-r border-slate-800">
            <TimeTravelReplay caseId={caseId} onForked={(newId) => {
              onProcessed();
            }} />
          </div>
        )}

        {/* Network Graph */}
        <div className="flex-1 relative bg-slate-950 border-l border-slate-800">
          <ReactFlow
            nodes={nodes.map(n => ({
              ...n,
              style: n.data.fullText ? { ...n.style, width: 220, padding: 10 } : n.style,
              data: {
                ...n.data,
                label: n.data.fullText ? (
                  <div title={n.data.fullText as string} className="cursor-help whitespace-pre-wrap break-words w-full text-xs leading-snug text-center">
                    {n.data.label as React.ReactNode}
                  </div>
                ) : n.data.label as React.ReactNode
              }
            }))}
            edges={edges}
            fitView 
            fitViewOptions={{ maxZoom: 1.2, padding: 0.2 }}
            proOptions={{ hideAttribution: true }}
            colorMode="dark"
          >
            <Background color="#1e293b" gap={16} size={1} />
            <Controls className="!bg-slate-900 !border-slate-800 !fill-slate-400" />
          </ReactFlow>
          <div className="absolute top-4 left-4 text-xs font-mono text-slate-500 tracking-widest uppercase">
            Entity Resolution Network
          </div>
        </div>
      </div>

      {/* Action Footer */}
      <div className="p-4 border-t border-slate-800 bg-slate-950 flex items-center justify-between">
        <div className="text-xs text-slate-500 font-mono flex items-center gap-4">
          <span><kbd className="bg-slate-800 px-2 py-1 rounded text-slate-300 border border-slate-700">A</kbd> Approve</span>
          <span><kbd className="bg-slate-800 px-2 py-1 rounded text-slate-300 border border-slate-700">R</kbd> Reject</span>
          <span><kbd className="bg-slate-800 px-2 py-1 rounded text-slate-300 border border-slate-700">E</kbd> Escalate</span>
        </div>
        
        <div className="flex gap-3">
          <button onClick={() => handleDecision("APPROVE")} disabled={processing} className="px-6 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-bold font-mono rounded flex items-center gap-2 transition-colors border border-slate-700">
            [A] APPROVE
          </button>
          <button onClick={() => handleDecision("DENY")} disabled={processing} className="px-6 py-2 bg-brand-red/20 hover:bg-brand-red/30 text-brand-red text-sm font-bold font-mono rounded flex items-center gap-2 transition-colors border border-brand-red/50">
            [R] REJECT
          </button>
          <button onClick={() => handleDecision("ESCALATE")} disabled={processing} className="px-6 py-2 bg-amber-500/20 hover:bg-amber-500/30 text-amber-500 text-sm font-bold font-mono rounded flex items-center gap-2 transition-colors border border-amber-500/50">
            [E] ESCALATE
          </button>
        </div>
      </div>

      {processing && (
        <div className="absolute inset-0 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center z-50">
          <div className="text-brand-blue font-mono text-lg flex items-center gap-3">
            <span className="animate-pulse">[~]</span> EXECUTING COMMAND(RESUME)...
          </div>
        </div>
      )}
    </div>
  );
}

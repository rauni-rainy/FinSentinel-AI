"use client";

import { useRef, useState } from "react";

type UploadState =
  | { status: "idle" }
  | { status: "pending"; filename: string }
  | { status: "saved"; filename: string; inserted: number; received?: number }
  | { status: "error"; message: string };

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function DataDropzone({ onUploadSuccess }: { onUploadSuccess: (rows: number) => void }) {
  const [state, setState] = useState<UploadState>({ status: "idle" });
  const [dragging, setDragging] = useState(false);
  const busy = useRef(false);
  const input = useRef<HTMLInputElement>(null);

  async function upload(file?: File) {
    if (!file || busy.current) return;
    setDragging(false);
    if (!/\.(csv|xlsx)$/i.test(file.name)) {
      setState({ status: "error", message: "Choose a CSV or XLSX ledger." });
      return;
    }
    busy.current = true;
    setState({ status: "pending", filename: file.name });
    try {
      const body = new FormData();
      body.append("file", file);
      const base = (process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");
      const response = await fetch(`${base}/upload-transactions`, { method: "POST", body });
      const receipt = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(typeof receipt?.detail === "string" ? receipt.detail : `Upload failed (HTTP ${response.status}).`);
      }
      if (!isCount(receipt?.rows_inserted) || (receipt.rows_received !== undefined &&
          (!isCount(receipt.rows_received) || receipt.rows_received < receipt.rows_inserted))) {
        throw new Error("Invalid upload receipt. Check the ledger before retrying.");
      }
      setState({ status: "saved", filename: file.name, inserted: receipt.rows_inserted, received: receipt.rows_received });
      onUploadSuccess(receipt.rows_inserted);
    } catch (error) {
      setState({ status: "error", message: error instanceof TypeError
        ? "Connection interrupted. Check the ledger before retrying."
        : error instanceof Error ? error.message : "Upload failed." });
    } finally {
      busy.current = false;
    }
  }

  const button = "rounded border border-slate-600 px-4 py-2 text-sm text-cyan-200 hover:border-cyan-400";
  return (
    <section className="rounded border border-slate-700 bg-slate-900/60 p-6">
      {state.status === "idle" && <>
        <input ref={input} type="file" accept=".csv,.xlsx" aria-label="Ledger file" className="hidden"
          onChange={event => void upload(event.target.files?.[0])} />
        <button type="button" onClick={() => input.current?.click()}
          onDragOver={event => { event.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={event => { event.preventDefault(); void upload(event.dataTransfer.files[0]); }}
          className={`w-full rounded border-2 border-dashed px-6 py-12 text-cyan-200 ${dragging ? "border-cyan-400" : "border-slate-600"}`}>
          Choose a ledger or drop a CSV / XLSX file
        </button>
      </>}
      {state.status === "pending" && <p role="status">Waiting for an upload receipt for {state.filename}…</p>}
      {state.status === "saved" && <>
        <div role="status" className="mb-5">
          <h2 className="font-semibold text-emerald-300">Upload receipt</h2>
          <p className="mt-2 break-all">{state.filename}</p>
          {state.received !== undefined && <p>{state.received} {state.received === 1 ? "row" : "rows"} received</p>}
          <p>{state.inserted} {state.inserted === 1 ? "row" : "rows"} inserted</p>
        </div>
        <button className={button} onClick={() => setState({ status: "idle" })}>Upload another ledger</button>
      </>}
      {state.status === "error" && <>
        <p role="alert" className="mb-4 text-red-300">{state.message}</p>
        <button className={button} onClick={() => setState({ status: "idle" })}>Choose another file</button>
      </>}
    </section>
  );
}

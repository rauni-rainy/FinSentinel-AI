"use client";

import { useState } from "react";
import Link from "next/link";
import { DataDropzone } from "../../components/DataDropzone";

export default function DataOpsPage() {
  const [totals, setTotals] = useState({ uploads: 0, rows: 0 });
  return (
    <main className="h-screen overflow-y-auto bg-slate-950 px-6 py-8 font-mono text-slate-100">
      <div className="mx-auto flex max-w-2xl flex-col gap-6">
        <Link className="text-sm text-cyan-300" href="/">← Investigator cockpit</Link>
        <header>
          <h1 className="text-3xl font-bold">Ledger uploads</h1>
          <p className="mt-2 text-sm text-slate-400">Upload a transaction file to see how many rows the database accepted.</p>
        </header>
        <DataDropzone onUploadSuccess={rows => setTotals(prev => ({ uploads: prev.uploads + 1, rows: prev.rows + rows }))} />
        <div className="flex flex-wrap gap-x-6 text-sm text-slate-400">
          <span>{totals.uploads} successful {totals.uploads === 1 ? "upload" : "uploads"}</span>
          <span>{totals.rows} {totals.rows === 1 ? "row" : "rows"} inserted this session</span>
        </div>
      </div>
    </main>
  );
}

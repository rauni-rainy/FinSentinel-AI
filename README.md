# FinSentinel AI

FinSentinel is a financial investigation project. Analysts upload a transaction ledger in the Next.js frontend. FastAPI parses the file, DuckDB normalizes the rows, and PostgreSQL stores the payments. The repository also contains a statistical screener, a LangGraph investigation graph, a reviewer cockpit, and reporting code.

## A workflow you can verify

Open **Ledger uploads** at `/data-ops`. A receipt shows the number of parsed input rows and the number of inserts that PostgreSQL confirmed. The page also totals successful receipts for the current visit. Investigation runs separately after commit.

For example, upload these three rows as a CSV:

```csv
id,amount
001,12.34
002,12.34
002,12.34
```

The expected receipt is **3 rows received, 2 rows inserted**. A separate database query should return IDs `001` and `002`, each with amount `12.34`. The browser integration test performs both checks. Repeating the file against that ledger returns HTTP 409 and leaves the two original rows in place.

| Input | Import behavior |
| --- | --- |
| CSV or XLSX with text transaction IDs | Preserves source IDs, including leading zeros. |
| Same ID and same normalized fields within a file | Inserts one payment. |
| Different IDs with otherwise equal fields | Preserves both payments. |
| Missing ID | Assigns an ID from the file's SHA-256 digest and row position. Exact file retries retain those IDs. Re-encoding or reordering a file changes anonymous IDs. |
| Conflicting ID within a file, or an ID already in PostgreSQL | Rejects the whole batch with HTTP 409. Concurrent uploads use the database primary key to enforce uniqueness. |
| Unreadable amount | Rejects the batch with HTTP 422. Amount parsing uses decimal arithmetic. The ledger should use one currency. |
| Missing or unrecognized timestamp | Stores SQL NULL. |
| Header-only ledger | Returns zero counts and schedules no investigation work. |

The receipt covers insertion. A successful nonempty batch schedules a background investigation. Its completion, case counts, model accuracy, and inference costs require their own measurements. Historical uploads created by older versions may have randomly assigned IDs and cannot reliably be matched to their original files.

## Follow one payment into review

Upload a ledger, open the triage queue at `/`, select a payment and expand its seven-day history. The cockpit shows the count and the contributing ledger IDs, timestamps and amounts. The interval starts exactly seven days before the payment and ends just before the payment timestamp. Rows with the same timestamp are excluded. The worker takes one database snapshot of this window at intake. Late imports can affect future investigations. Reopening or resuming the original case reads the saved snapshot. Missing account or time is displayed as unavailable. A measured count of zero means the window was searched and contained no prior rows.

The classifier uses amount deviation, device and merchant history, and payment count. A familiar low-value payment can finish screening without a model call. A payment at or above the configured absolute amount threshold pauses even when the classifier returns `PASS`. Investigation closure requires a reviewer to resume the LangGraph interrupt. The existing amount-based score is a triage heuristic. It has no measured fraud probability attached to it.

Ollama can supply a suggested typology. If the service is unavailable or returns invalid output, the cockpit labels the source as rule-based. Case retrieval uses measured cosine distances from stored `nomic-embed-text` vectors. Legacy vectors have unknown provenance and require re-embedding for this search. Apply the latest Alembic revision before running the worker. Configure `OLLAMA_BASE_URL` for the backend's network and `HIGH_RISK_AMOUNT_THRESHOLD` for the ledger currency (default 10000). A successful upload receipt confirms the ledger commit. The in-process background worker still needs a durable retry mechanism to recover automatically from a process crash.

## Reproduce the checks

The [verification workflow](.github/workflows/upload-receipt.yml) provisions PostgreSQL, builds the frontend, runs the tests, and launches Chromium. For a local run, use Python 3.12, Node 22, and a disposable PostgreSQL database whose test user can create schemas. From the repo root with a Python virtual environment active:

```bash
python -m pip install -r backend/tests/requirements-investigation.txt
npm ci --prefix frontend
(cd frontend && npx playwright install chromium)
npm --prefix frontend test
npm --prefix frontend run build
export UPLOAD_TEST_DATABASE_URL='postgresql+psycopg://test_user:test_password@127.0.0.1:5432/receipt_test'
export UPLOAD_BROWSER_TEST=1
python -m pytest -q -s backend/tests/test_ingestion.py backend/tests/test_upload_receipt.py backend/tests/test_history_evidence.py backend/tests/test_agent.py backend/tests/test_investigation_graph.py backend/tests/test_fork_time_travel.py backend/tests/test_fast_path.py
```

In PowerShell, use `$env:UPLOAD_TEST_DATABASE_URL = '...'` and `$env:UPLOAD_BROWSER_TEST = '1'`. Run the Playwright install command from the frontend directory. An installed Edge browser can be selected with `$env:PW_CHANNEL = 'msedge'`.

Each database test creates a uniquely named schema with the application's transaction table, queries it on a separate connection, and removes the schema afterward. The browser fixture starts the production frontend on port 3141 and the FastAPI app on an ephemeral loopback port. It forwards the browser's multipart upload to that isolated API. A test recorder receives the background sweep call. Two additional browser scenarios supply controlled API replies for error, retry, and zero-count checks. Running the suite without the database URL or browser flag reports the corresponding tests as skipped.

The investigation browser test uploads two equal-amount targets against accounts with one and twelve qualifying prior payments. It compares the displayed IDs with a separate SQL query. These fixtures are synthetic. The investigation suite runs the real upload worker and uses PostgreSQL checkpoints. Set `PGVECTOR_TEST=1` with a pgvector-enabled disposable database to exercise the migrations and an independently calculable similarity result. Set `LIVE_OLLAMA_TEST=1` with the configured reasoning model running locally to exercise a live model response. CI exercises the offline path and database retrieval.

### What the checks exercise

- [Importer and storage tests](backend/tests/test_upload_receipt.py) cover CSV and XLSX uploads, all three bundled synthetic ledgers, whole-batch rollback, and the records passed to the background task.
- [Normalization tests](backend/tests/test_ingestion.py) check currency formatting, duplicate rows, and timestamp handling.
- [Browser tests](frontend/tests/browser/upload.spec.mjs) check the receipt and session counters through the public upload form.
- [Demo inputs](demo_data/) include retail, procurement, and accounts-payable ledgers. For example, the retail fixture contains seven payments.

On December 7, 2026, the local Windows run used Python 3.12, Node 22, PostgreSQL 19 and headless Edge. The production frontend built successfully. Pytest reported 15 passed and three framework deprecation warnings. The browser portion of that run reported three Playwright scenarios passed. All 23 rows across the three bundled ledgers were accounted for in the database tests. The CI configuration targets PostgreSQL 16 and Chromium.

## Other project components

| Component | Entry point |
| --- | --- |
| Investigation orchestration | [LangGraph graph](backend/agents/graph.py) and [nodes](backend/agents/nodes.py) |
| Statistical screening | [Fast path](backend/services/fast_path.py) |
| Investigation and reviewer UI | [Cockpit](frontend/app/page.tsx) |
| Reporting and SQL | [Reporting agent](backend/agents/reporting.py) and [SQL agent](backend/agents/sql_agent.py) |
| Persistence and migrations | [Models](backend/models.py) and [Alembic revisions](backend/alembic/versions/) |
| Architecture and review requirements | [Project constitution](AGENTS.md) |

The [Compose configuration](docker-compose.yml) describes the frontend, backend, and pgvector-enabled PostgreSQL services. For the upload UI, `NEXT_PUBLIC_BACKEND_URL` is the API address reachable by the **browser** when the frontend is built. It defaults to `http://localhost:8000` for local development. The full investigation stack uses database migrations and a reachable Ollama service for model-generated suggestions.

<details>
<summary>Earlier prototype screenshots</summary>

<img width="1919" height="874" alt="Screenshot 2026-08-21 020424" src="https://github.com/user-attachments/assets/08546986-8778-464c-8f8e-9a75c4c297b9" />
<img width="1915" height="872" alt="Screenshot 2026-08-21 020457" src="https://github.com/user-attachments/assets/3ce1f449-4cec-4d75-bfbc-f37e659174c8" />
<img width="1919" height="859" alt="Screenshot 2026-08-21 015943" src="https://github.com/user-attachments/assets/b1be95d5-7413-4b5a-ac12-e69a992b0422" />
<img width="1918" height="957" alt="Screenshot 2026-08-21 020522" src="https://github.com/user-attachments/assets/71ce6885-4c8a-4663-ac7e-7fc6b715ea4f" />
<img width="1919" height="871" alt="Screenshot 2026-08-21 020537" src="https://github.com/user-attachments/assets/688e8229-2d34-417d-abc3-65915aa5c4a4" />
<img width="1862" height="779" alt="Screenshot 2026-08-21 020647" src="https://github.com/user-attachments/assets/390807a2-9e83-4edb-9c07-1fd3f6ed23f8" />
<img width="1762" height="776" alt="Screenshot 2026-08-21 020658" src="https://github.com/user-attachments/assets/839ed2a3-6200-42f9-a9c1-fd547f9cc56f" />

</details>

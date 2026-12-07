"""Set UPLOAD_TEST_DATABASE_URL to a disposable PostgreSQL database to run these tests."""
import io
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from models import Transaction


@pytest.fixture
def upload_app(monkeypatch):
    url = os.getenv("UPLOAD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set UPLOAD_TEST_DATABASE_URL to exercise PostgreSQL")
    schema = "upload_test_" + uuid.uuid4().hex
    admin = create_engine(url)
    isolated_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    database = create_engine(isolated_url)
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        Transaction.__table__.create(database)
        monkeypatch.setenv("DATABASE_URL", isolated_url.render_as_string(hide_password=False))
        import main
        batches = []
        monkeypatch.setattr(main, "background_anomaly_sweep", batches.append)
        yield TestClient(main.app), database, batches
    finally:
        database.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_receipt_matches_committed_transactions(upload_app, kind):
    client, database, batches = upload_app
    frame = pd.DataFrame({"Txn ID": ["001", "002", "002"], "Txn Amt ($)": ["$50.25"] * 3})
    buffer = io.BytesIO()
    if kind == "csv":
        frame.to_csv(buffer, index=False)
    else:
        frame.to_excel(buffer, index=False)
    response = client.post("/upload-transactions", files={"file": (f"ledger.{kind}", buffer.getvalue())})
    assert response.status_code == 200, response.text
    assert response.json()["rows_received"] == 3
    assert response.json()["rows_inserted"] == 2
    table = Transaction.__table__
    with database.connect() as connection:
        assert connection.execute(select(table.c.id, table.c.amount).order_by(table.c.id)).all() == [
            ("001", 50.25), ("002", 50.25)
        ]
    assert len(batches) == 1
    assert {row["id"] for row in batches[0]} == {"001", "002"}


def test_conflicting_upload_rolls_back_whole_batch(upload_app):
    client, database, batches = upload_app
    def post_csv(data):
        return client.post("/upload-transactions", files={"file": ("batch.csv", data)})
    assert post_csv(b"id,amount\nA,1\n").status_code == 200
    assert post_csv(b"id,amount\nB,2\nA,3\n").status_code == 409
    with database.connect() as connection:
        assert connection.execute(select(Transaction.id, Transaction.amount)).all() == [("A", 1)]
    assert len(batches) == 1


def test_anonymous_equal_rows_survive_and_exact_file_retry_is_safe(upload_app):
    client, database, batches = upload_app
    files = {"file": ("ledger.csv", b"account_id,amount\nACC,10\nACC,10\n")}
    assert client.post("/upload-transactions", files=files).json()["rows_inserted"] == 2
    assert client.post("/upload-transactions", files=files).status_code == 409
    with database.connect() as connection:
        assert len(set(connection.scalars(select(Transaction.id)))) == 2
    assert len(batches) == 1


def test_concurrent_replay_commits_and_schedules_once(upload_app):
    client, database, batches = upload_app
    start = threading.Barrier(2)

    def upload():
        start.wait(timeout=5)
        return client.post("/upload-transactions", files={"file": ("ledger.csv", b"id,amount\n001,1\n")})

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(upload) for _ in range(2)]
        assert sorted(f.result().status_code for f in futures) == [200, 409]
    with database.connect() as connection:
        assert connection.scalars(select(Transaction.id)).all() == ["001"]
    assert len(batches) == 1


def test_header_only_upload(upload_app):
    client, database, batches = upload_app
    response = client.post("/upload-transactions", files={"file": ("empty.csv", b"id,amount\n")})
    assert response.status_code == 200
    assert response.json()["rows_received"] == response.json()["rows_inserted"] == 0
    assert not batches


@pytest.mark.parametrize("filename,count,sample_id,date", [
    ("bcg_shadow_accounts_payable.csv", 10, "TXN-AP-9002", "2026-08-15"),
    ("m_and_a_procurement_due_diligence.csv", 6, "INV-MA-001", "2026-08-10"),
    ("retail_banking_ato_spike.csv", 7, None, None),
])
def test_bundled_ledger(upload_app, filename, count, sample_id, date):
    client, database, batches = upload_app
    contents = (Path(__file__).resolve().parents[2] / "demo_data" / filename).read_bytes()
    receipt = client.post("/upload-transactions", files={"file": (filename, contents)})
    assert receipt.status_code == 200
    assert receipt.json()["rows_received"] == receipt.json()["rows_inserted"] == count
    with database.connect() as connection:
        dates = dict(connection.execute(select(Transaction.id, Transaction.timestamp)).all())
    assert len(dates) == count
    assert all(dates.values())
    if sample_id is not None:
        assert dates[sample_id].date().isoformat() == date
    assert len(batches[0]) == count


@pytest.mark.parametrize("body,status", [
    (b"id,amount\nA,1\nB,pending\n", 422),
    (b"id,amount\nA,1\nA,2\n", 409),
])
def test_bad_batch_creates_no_payment_or_background_job(upload_app, body, status):
    client, database, batches = upload_app
    assert client.post("/upload-transactions", files={"file": ("ledger.csv", body)}).status_code == status
    with database.connect() as connection:
        assert connection.execute(select(Transaction.id)).all() == []
    assert not batches


@pytest.mark.skipif(os.getenv("UPLOAD_BROWSER_TEST") != "1", reason="set UPLOAD_BROWSER_TEST=1 with a built frontend")
def test_browser_receipt_against_database(upload_app):
    import uvicorn

    client, database, batches = upload_app
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(client.app, lifespan="off", log_level="warning"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < deadline, "upload API failed to start"
                time.sleep(0.05)
            subprocess.run(
                ["node", "node_modules/@playwright/test/cli.js", "test", "--reporter=line"],
                cwd=frontend, env={**os.environ, "UPLOAD_TEST_HTTP_URL": f"http://127.0.0.1:{port}"},
                check=True, timeout=120,
            )
        finally:
            server.should_exit = True
            worker.join(timeout=10)
    with database.connect() as connection:
        assert connection.execute(select(Transaction.id, Transaction.amount).order_by(Transaction.id)).all() == [
            ("001", Decimal("12.34")), ("002", Decimal("12.34")),
        ]
    assert len(batches) == 1

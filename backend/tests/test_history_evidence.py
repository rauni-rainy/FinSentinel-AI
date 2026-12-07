"""Exercise the real upload worker and reload its persisted graph checkpoints."""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from models import AuditLog, Transaction

T = datetime(2026, 12, 7, 12)


def seed_history(database):
    rows = [("A01", "A", T - timedelta(days=7))]
    rows += [(f"B{i:02}", "B", T - timedelta(hours=i)) for i in range(1, 13)]
    for account in ("A", "B"):
        rows.extend((account + suffix, account, T + offset) for suffix, offset in [
            ("-old", -timedelta(days=7, microseconds=1)), ("-same", timedelta()), ("-future", timedelta(hours=1))])
    with database.begin() as conn:
        conn.execute(Transaction.__table__.insert(), [
            dict(id=i, account_id=a, timestamp=t, amount=500, device_id="old", merchant_id="shop")
            for i, a, t in rows])


def submit(client, data):
    resp = client.post("/upload-transactions", files={"file": ("events.csv", data)})
    assert resp.status_code == 200, resp.text


TARGETS = "id,account_id,timestamp,amount,device_id,merchant_id\n" + "".join(
    f"target-{a},{a},{T},500,new,shop\n" for a in ("A", "B"))


def test_snapshot_on_real_upload_and_resume(investigation):
    client, database = investigation
    seed_history(database)
    submit(client, TARGETS)
    cases = {item["account"]: item["thread_id"] for item in client.get("/cases/pending").json()}
    assert set(cases) == {"A", "B"}
    for account, count in [("A", 1), ("B", 12)]:
        url = "/cases/" + cases[account]
        case = client.get(url).json()
        ev = case["activity_evidence"]
        assert ev["prior_count"] == count and case["reasoning_source"] == "rules"
        with database.begin() as conn:
            expected = conn.scalars(select(Transaction.id).where(
                Transaction.account_id == account, Transaction.timestamp >= T - timedelta(days=7),
                Transaction.timestamp < T).order_by(Transaction.timestamp, Transaction.id)).all()
            assert [r["id"] for r in ev["rows"]] == expected
            conn.execute(Transaction.__table__.insert().values(id=account+"-late", account_id=account,
                         timestamp=T-timedelta(hours=2), amount=500))
        assert client.get(url).json()["activity_evidence"] == ev
        assert client.post(url + "/resume", json={"decision": "ESCALATE"}).status_code == 200
        assert client.get(url).json()["activity_evidence"] == ev
        assert client.post(url + "/resume", json={"decision": "DENY"}).status_code == 409
    assert client.get("/cases/pending").json() == []


def test_high_value_pass_still_interrupts(investigation, monkeypatch):
    client, database = investigation
    monkeypatch.setenv("HIGH_RISK_AMOUNT_THRESHOLD", "500")
    monkeypatch.setenv("ESCALATION_WINDOW_MINUTES", "0")
    seed_history(database)
    submit(client, f"id,account_id,timestamp,amount,device_id,merchant_id\npass,A,{T},500,old,shop\n")
    pending = client.get("/cases/pending").json()
    assert len(pending) == 1
    assert pending[0]["escalated_at"]
    case = client.get("/cases/" + pending[0]["thread_id"]).json()
    assert case["fast_screen_result"] == "PASS"
    with database.connect() as conn:
        assert not conn.scalars(select(AuditLog.action_type).where(AuditLog.node_name == "investigate")).all()
    url = "/cases/" + pending[0]["thread_id"]
    assert client.get(url + "/history").json()[0]["next"] == ["human_review_gate"]
    assert client.post(url + "/resume", json={"decision": "ESCALATE"}).status_code == 200
    assert client.get("/cases/pending").json() == []


def test_missing_data_and_audit_failure(investigation):
    client, database = investigation
    submit(client, f"id,account_id,timestamp,amount\nx,,{T},5\ny,B,,5\n")
    cases = client.get("/cases/pending").json()
    assert len(cases) == 2
    for pending in cases:
        ev = client.get("/cases/" + pending["thread_id"]).json()["activity_evidence"]
        assert ev["status"] == "unavailable" and ev["prior_count"] is None
    from agents import audit
    from agents.nodes import intake_node
    with database.begin() as conn:
        conn.execute(text("ALTER TABLE audit_logs RENAME TO disabled_audit_logs"))
    with pytest.raises(audit.AuditWriteError):
        intake_node({"transaction": {"transaction_id": "blocked", "account_id": "A", "timestamp": T.isoformat()}})


@pytest.mark.skipif(os.getenv("UPLOAD_BROWSER_TEST") != "1", reason="requires a built frontend")
def test_browser_evidence_matches_sql(investigation):
    from browser_server import run_browser
    client, database = investigation
    seed_history(database)
    expected = {}
    with database.connect() as conn:
        for account in ("A", "B"):
            expected[account] = list(conn.scalars(text("""
                SELECT id FROM transactions WHERE account_id = :account
                AND timestamp >= :start AND timestamp < :end ORDER BY timestamp, id
            """), {"account": account, "start": T - timedelta(days=7), "end": T}))
    run_browser(client.app, "activity.spec.mjs", TARGET_LEDGER=TARGETS, EXPECTED_ACTIVITY=json.dumps(expected))


@pytest.mark.skipif(os.getenv("LIVE_OLLAMA_TEST") != "1", reason="requires local Ollama with the configured model")
def test_live_model_reasoning(investigation, monkeypatch):
    from agents.nodes import intake_node, investigate_node
    _, database = investigation
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_TIMEOUT_SECONDS", "180")
    seed_history(database)
    state = {"transaction": {"transaction_id": "live", "account_id": "A", "amount": 500, "timestamp": T.isoformat()}}
    state.update(intake_node(state))
    assert state["activity_evidence"]["prior_count"] == 1
    result = investigate_node(state)
    assert result["reasoning_source"] == "ollama"
    with database.connect() as conn:
        record = conn.execute(select(AuditLog.result).where(AuditLog.action_type == "llm_result")).scalar_one()
    assert json.loads(record["content"])["typology_match"] == result["investigation_notes"]["typology_match"]


@pytest.mark.skipif(os.getenv("PGVECTOR_TEST") != "1", reason="requires PostgreSQL with pgvector installed")
@pytest.mark.parametrize("investigation", ["migrated"], indirect=True)
def test_similarity_on_migrated_schema(investigation, monkeypatch):
    from agents import nodes
    from models import HistoricalCase
    client, database = investigation
    # Known orthogonal directions give an independently calculable cosine score.
    unit = [1.0] + [0.0] * 767
    monkeypatch.setattr(nodes.OllamaEmbeddings, "embed_query", lambda self, prompt: unit)
    with database.begin() as conn:
        for case_id, vector in [("same", unit), ("other", [0.0, 1.0] + [0.0] * 766), ("empty", [0.0] * 768)]:
            conn.execute(HistoricalCase.__table__.insert().values(id=case_id, summary=case_id, nomic_embedding=vector))
        conn.execute(HistoricalCase.__table__.insert().values(id="legacy", embedding=[1.0] * 1536))
    submit(client, f"id,account_id,timestamp,amount\nvector-test,A,{T},500\n")
    pending = client.get("/cases/pending").json()
    case = client.get("/cases/" + pending[0]["thread_id"]).json()
    assert [(c["id"], c["cosine_similarity"]) for c in case["similar_cases"]] == [("same", 1.0), ("other", 0.0)]

from sqlalchemy import select
from models import AuditLog, Transaction


def test_safe_transaction_bypasses_llm(investigation):
    client, database = investigation
    from datetime import datetime
    with database.begin() as conn:
        conn.execute(Transaction.__table__.insert().values(id="prior", account_id="A", amount=25,
                     timestamp=datetime(2026, 12, 6), device_id="d", merchant_id="m"))
    body = "id,account_id,amount,timestamp,device_id,merchant_id\nsafe,A,25,2026-12-07,d,m"
    assert client.post("/upload-transactions", files={"file": ("ledger.csv", body)}).status_code == 200
    assert client.get("/cases/pending").json() == []
    with database.connect() as conn:
        actions = conn.scalars(select(AuditLog.action_type).where(AuditLog.execution_id == "safe")).all()
    assert "screen_pass" in actions
    assert "llm_invoke" not in actions
    assert "investigation_completed" not in actions

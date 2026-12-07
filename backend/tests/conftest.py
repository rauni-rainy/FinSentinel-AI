"""Exercise the real upload worker and reload its persisted graph checkpoints."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from models import AuditLog, ModelTrustScore, Transaction

@pytest.fixture
def investigation(monkeypatch, request):
    url = os.getenv("UPLOAD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a disposable PostgreSQL test database")
    schema = "history_test_" + uuid.uuid4().hex
    admin = create_engine(url)
    scoped = make_url(url).update_query_dict({"options": f"-csearch_path={schema},public"})
    database = create_engine(scoped)
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        monkeypatch.setenv("DATABASE_URL", scoped.render_as_string(hide_password=False))
        monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:1")
        if getattr(request, "param", None) == "migrated":
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                           cwd=Path(__file__).resolve().parents[1], check=True)
        else:
            Transaction.__table__.create(database)
            AuditLog.__table__.create(database)
            ModelTrustScore.__table__.create(database)
        from agents import audit
        import main
        monkeypatch.setattr(audit, "SessionLocal", sessionmaker(bind=database))
        yield TestClient(main.app), database
    finally:
        database.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()

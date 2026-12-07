def test_checkpoint_history_and_fork_without_mutation(investigation):
    client, _ = investigation
    txn = "id,account_id,amount,timestamp\noriginal,A,250,2026-12-07"
    assert client.post("/upload-transactions", files={"file": ("ledger.csv", txn)}).status_code == 200
    original = "/cases/" + client.get("/cases/pending").json()[0]["thread_id"]
    history = client.get(original + "/history").json()
    paused = next(h for h in history if "human_review_gate" in h["next"])
    payload = {"checkpoint_id": paused["checkpoint_id"], "overrides": {"calibrated_confidence": 0.55}}
    result = client.post(original + "/fork", json=payload)
    assert result.status_code == 200, result.text
    fork = "/cases/" + result.json()["new_thread_id"]
    assert client.get(fork).json()["calibrated_confidence"] == 0.55
    assert client.get(fork).json()["activity_evidence"] == paused["values"]["activity_evidence"]
    assert len(client.get("/cases/pending").json()) == 2
    assert client.post(fork + "/resume", json={"decision": "DENY"}).status_code == 200
    assert client.get(original + "/history").json() == history
    assert len(client.get("/cases/pending").json()) == 1
    payload["overrides"] = {"activity_evidence": {"prior_count": 100}}
    assert client.post(original + "/fork", json=payload).status_code == 422
    payload["overrides"] = {"transaction": {"account_id": "ACC_UNKNOWN"}}
    changed = client.post(original + "/fork", json=payload)
    assert changed.status_code == 200
    assert client.get("/cases/" + changed.json()["new_thread_id"]).json()["activity_evidence"]["status"] == "unavailable"

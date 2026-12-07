from datetime import datetime, timedelta, timezone
from statistics import fmean, pstdev

from sqlalchemy import select
from models import Transaction
from services.fast_path import classify_signals, ScreenResult


def measure_activity(session, transaction):
    """Capture one SELECT's event-time window, including the exact supporting rows."""
    account = transaction.get("account_id")
    try:
        end = datetime.fromisoformat(str(transaction.get("timestamp")))
        if end.tzinfo is not None:
            end = end.astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        end = None
    if not account or account in {"ACC_UNKNOWN", "ACC-UNKNOWN"} or end is None:
        return {"status": "unavailable", "prior_count": None, "rows": [],
                "reason": "Missing account or transaction timestamp."}, ScreenResult.AMBIGUOUS.value

    start = end - timedelta(days=7)
    entries = session.execute(select(Transaction.id, Transaction.timestamp, Transaction.amount,
                                     Transaction.device_id, Transaction.merchant_id).where(
        Transaction.account_id == account, Transaction.timestamp >= start, Transaction.timestamp < end,
        Transaction.id != transaction["transaction_id"]
    ).order_by(Transaction.timestamp, Transaction.id)).all()
    amounts = [float(entry.amount) for entry in entries if entry.amount is not None]
    amount = float(transaction["amount"])
    deviation = pstdev(amounts) if len(amounts) >= 2 else 0
    z = abs(amount - fmean(amounts)) / deviation if deviation else None
    changed_constant = len(amounts) >= 2 and deviation == 0 and amount != amounts[0]
    device, merchant = transaction.get("device_id"), transaction.get("merchant_id")
    seen_device = bool(device and device not in {"DEV_UNKNOWN", "DEV-UNKNOWN"} and any(r.device_id == device for r in entries))
    seen_merchant = bool(merchant and merchant not in {"VENDOR_UNKNOWN", "M-UNKNOWN"} and any(r.merchant_id == merchant for r in entries))
    route = classify_signals(float("inf") if changed_constant else z or 0, seen_device, seen_merchant, len(entries) + 1)
    return {
        "status": "measured", "window_start": start.isoformat(), "window_end": end.isoformat(),
        "prior_count": len(entries), "amount_z_score": z, "changed_constant_amount": changed_constant,
        "device_seen": seen_device, "merchant_seen": seen_merchant,
        "rows": [{"id": r.id, "timestamp": r.timestamp.isoformat(), "amount": str(r.amount) if r.amount is not None else None}
                 for r in entries],
    }, route.value

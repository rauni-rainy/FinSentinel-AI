from decimal import Decimal
from uuid import uuid4

import duckdb
import pandas as pd


ALIASES = {
    "account_id": ("client account", "acct num", "account", "acc_id"),
    "timestamp": ("date", "time"),
    "amount": ("txn amt ($)", "price", "payment", "total", "transaction_value"),
    "merchant_category": ("category", "industry", "mcc", "vendor_type", "commodity_group"),
    "merchant_id": ("vendor", "merchant", "supplier", "payee", "client name"),
    "device_id": ("device", "terminal", "source_ip", "ip_address"),
    "geo": ("geo", "region", "country", "location"),
}


def canonical_header(header):
    name = str(header).strip().lower()
    if name in {"id", "txn id", "txn_id", "transaction id", "transaction_id", "invoice_num"}:
        return "id"
    if name in ALIASES:
        return name
    if name == "ip":
        return "device_id"
    return next((field for field, aliases in ALIASES.items()
                 if any(alias in name for alias in aliases)), name)


def clean_transaction_data(df: pd.DataFrame, file_digest: str | None = None) -> pd.DataFrame:
    """Normalize a single ledger. Source IDs identify payments across file uploads."""
    frame = df.rename(columns=canonical_header)
    fields = ["id", *ALIASES]
    if frame.columns[frame.columns.isin(fields)].has_duplicates:
        raise ValueError("Multiple columns map to the same transaction field.")
    frame = frame.reindex(columns=fields).copy()
    ids = frame["id"].astype("string").str.strip()
    # The same bytes and row position give an anonymous payment a repeatable identity.
    batch = file_digest or uuid4().hex
    frame["id"] = [f"file-{batch}-{pos}" if pd.isna(value) or value == "" else value
                   for pos, value in enumerate(ids, start=1)]
    with duckdb.connect(":memory:") as connection:
        connection.execute("SET TimeZone = 'UTC'")
        connection.register("raw_transactions", frame)
        rows = connection.execute("""
            SELECT id, COALESCE(NULLIF(TRIM(account_id::VARCHAR), ''), 'ACC_UNKNOWN') AS account_id,
                   COALESCE(TRY_CAST(timestamp AS TIMESTAMPTZ)::TIMESTAMP,
                            TRY_STRPTIME(timestamp::VARCHAR, ['%m/%d/%Y', '%Y.%m.%d'])) AS timestamp,
                   TRIM(amount::VARCHAR) AS amount,
                   COALESCE(NULLIF(TRIM(merchant_category::VARCHAR), ''), 'CATEGORY_UNKNOWN') AS merchant_category,
                   COALESCE(NULLIF(TRIM(merchant_id::VARCHAR), ''), 'VENDOR_UNKNOWN') AS merchant_id,
                   COALESCE(NULLIF(TRIM(device_id::VARCHAR), ''), 'DEV_UNKNOWN') AS device_id,
                   COALESCE(NULLIF(TRIM(geo::VARCHAR), ''), 'GEO_UNKNOWN') AS geo
            FROM raw_transactions
        """).df()
    amounts = rows["amount"].astype("string")
    valid = amounts.str.fullmatch(r"[-+]?[$€£]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", na=False)
    numbers = amounts.where(valid).str.replace(r"[$€£,]", "", regex=True)
    rows["amount"] = [Decimal(value) if pd.notna(value) else None for value in numbers]
    return rows.drop_duplicates(ignore_index=True)

import pandas as pd
 
NON_PRODUCT_CODES = {
    "POST", "DOT", "M", "BANK CHARGES", "ADJUST", "ADJUST2",
    "D", "CRUK", "PADS", "C2", "S", "B", "TEST001", "TEST002",
}
 
CLEAN_COLUMNS = [
    "invoice_no",
    "stock_code",
    "description",
    "quantity",
    "invoice_date",
    "unit_price",
    "line_total",
    "customer_id",
    "country",
    "is_cancelled",
    "is_missing_customer_id",
    "is_non_product_fee",
    "source_file",
    "source_sheet",
]
 
QUARANTINE_COLUMNS = [
    "invoice_no",
    "stock_code",
    "description",
    "quantity",
    "invoice_date",
    "unit_price",
    "customer_id",
    "country",
    "dq_reason",
    "source_file",
]

def transform_retail_data(raw_df: pd.DataFrame):
    df = raw_df.copy()
    raw_row_count = len(df)
    print(f"[TRANSFORM] Starting validation on {raw_row_count:,} raw records...")
 
    #string normalization
    df["invoice_no"] = df["invoice_no"].astype(str).str.strip().str.upper()
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df["description"] = (
        df["description"]
        .fillna("UNKNOWN DESCRIPTION")
        .astype(str)
        .str.replace(r"[\r\n]+", " ", regex=True)
        .str.strip()
    )
    df["country"] = df["country"].fillna("Unspecified").astype(str).str.strip()
 
    #removing trailing 0s from customer ID
    raw_cust = df["customer_id"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    is_missing_cust = df["customer_id"].isna() | raw_cust.isin(["", "nan", "None", "NaN", "NAN"])
    df["customer_id"] = raw_cust.where(~is_missing_cust, "GUEST_UNKNOWN")
    df["is_missing_customer_id"] = is_missing_cust
 
    #fixing data types
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    df["invoice_date_parsed"] = pd.to_datetime(df["invoice_date"], errors="coerce")
 
    #domain flags
    df["is_cancelled"] = df["invoice_no"].str.startswith("C")
    df["is_non_product_fee"] = (
        df["stock_code"].isin(NON_PRODUCT_CODES) | df["stock_code"].str.startswith("GIFT_")
    )
 
    #data validation
    quarantine_parts: list[pd.DataFrame] = []
    def _quarantine_mask(frame: pd.DataFrame, mask: pd.Series, reason: str):
        bad = frame.loc[
            mask,
            [
                "invoice_no",
                "stock_code",
                "description",
                "quantity",
                "invoice_date",
                "unit_price",
                "customer_id",
                "country",
                "source_file",
            ],
        ].copy()
        if not bad.empty:
            bad["invoice_date"] = bad["invoice_date"].astype(str)
            bad["dq_reason"] = reason
            quarantine_parts.append(bad[QUARANTINE_COLUMNS])
        return frame.loc[~mask].copy()
 
    #null values
    mask_invalid_core = (
        df["invoice_date_parsed"].isna()
        | df["quantity"].isna()
        | df["unit_price"].isna()
        | df["invoice_no"].isin(["", "NAN", "NONE"])
        | df["stock_code"].isin(["", "NAN", "NONE"])
    )
    df = _quarantine_mask(df, mask_invalid_core, "INVALID_OR_MISSING_CORE_FIELDS")
 
    #invalid prices (wrong basically)
    mask_bad_price = df["unit_price"] <= 0
    df = _quarantine_mask(df, mask_bad_price, "NON_POSITIVE_UNIT_PRICE")
 
    #zero quantity
    mask_zero_qty = df["quantity"] == 0
    df = _quarantine_mask(df, mask_zero_qty, "ZERO_QUANTITY")
 
    #negative quantity (on non-cancelled rows)
    mask_neg_qty_non_cancel = (df["quantity"] < 0) & (~df["is_cancelled"])
    df = _quarantine_mask(df, mask_neg_qty_non_cancel, "NEGATIVE_QTY_WITHOUT_CANCEL_PREFIX")
 
    #positive quantity on cancelled rows
    mask_pos_qty_cancel = (df["quantity"] > 0) & df["is_cancelled"]
    df = _quarantine_mask(df, mask_pos_qty_cancel, "CANCELLED_INVOICE_POSITIVE_QTY")
 
    #dupes
    dedup_subset = [
        "invoice_no",
        "stock_code",
        "description",
        "quantity",
        "invoice_date_parsed",
        "unit_price",
        "customer_id",
        "country",
    ]
    mask_duplicates = df.duplicated(subset=dedup_subset, keep="first")
    duplicate_row_count = int(mask_duplicates.sum())
    df = _quarantine_mask(df, mask_duplicates, "EXACT_DUPLICATE_ROW")
 
    #finalize validated rows
    df["invoice_date"] = df["invoice_date_parsed"]
    df["quantity"] = df["quantity"].round(0).astype(int)
    df["unit_price"] = df["unit_price"].round(4)
    df["line_total"] = (df["quantity"] * df["unit_price"]).round(4)
 
    clean_df = df[CLEAN_COLUMNS].reset_index(drop=True)
 
    if quarantine_parts:
        quarantine_df = pd.concat(quarantine_parts, ignore_index=True)
    else:
        quarantine_df = pd.DataFrame(columns=QUARANTINE_COLUMNS)
 
    metrics = {
        "raw_row_count": int(raw_row_count),
        "valid_row_count": int(len(clean_df)),
        "quarantined_row_count": int(len(quarantine_df)),
        "duplicate_row_count": duplicate_row_count,
        "missing_customer_count": int(clean_df["is_missing_customer_id"].sum()),
        "cancelled_row_count": int(clean_df["is_cancelled"].sum()),
    }
 
    print(
        f"[TRANSFORM] Done: {metrics['valid_row_count']:,} valid | "
        f"{metrics['quarantined_row_count']:,} quarantined "
        f"({metrics['duplicate_row_count']:,} duplicates) | "
        f"{metrics['missing_customer_count']:,} guest checkouts | "
        f"{metrics['cancelled_row_count']:,} cancellations"
    )
    return clean_df, quarantine_df, metrics
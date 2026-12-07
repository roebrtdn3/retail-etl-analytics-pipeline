import io
from pathlib import Path
import pandas as pd
import psycopg2
from src.config import PG_CONFIG
 
 
def get_connection():
    return psycopg2.connect(**PG_CONFIG)

def execute_sql_file(conn, sql_path: Path):
    print(f"[SQL] Executing {sql_path.name}...")
    with open(sql_path, "r", encoding="utf-8") as f:
        sql_script = f.read()
    with conn.cursor() as cur:
        cur.execute(sql_script)
  
def _copy_dataframe(conn, df: pd.DataFrame, table_name: str, columns: list[str]):
    if df.empty: #verify
        return
 
    buffer = io.StringIO()
    df[columns].to_csv(buffer, index=False, header=False, na_rep="\\N")
    buffer.seek(0)
 
    col_list = ", ".join(columns)
    copy_sql = f"COPY {table_name} ({col_list}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')"
    with conn.cursor() as cur:
        cur.copy_expert(copy_sql, buffer)

def load_to_postgres(
    clean_df: pd.DataFrame,
    quarantine_df: pd.DataFrame,
    metrics: dict,
    files_processed: int,
    execution_seconds: float,
    ddl_path: Path,
    marts_path: Path,
):
    conn = get_connection()
    try:
        with conn:
            execute_sql_file(conn, ddl_path)
 
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE clean.transactions RESTART IDENTITY;")
                cur.execute("TRUNCATE TABLE clean.dq_quarantine RESTART IDENTITY;")
 
            print(f"[LOAD] Bulk COPY {len(clean_df):,} rows into clean.transactions...")
            _copy_dataframe(conn, clean_df, "clean.transactions", list(clean_df.columns))
 
            print(f"[LOAD] Bulk COPY {len(quarantine_df):,} rows into clean.dq_quarantine...")
            _copy_dataframe(conn, quarantine_df, "clean.dq_quarantine", list(quarantine_df.columns))
 
            execute_sql_file(conn, marts_path)
 
            insert_log_sql = """
                INSERT INTO clean.etl_run_log (
                    files_processed,
                    raw_row_count,
                    valid_row_count,
                    quarantined_row_count,
                    duplicate_row_count,
                    missing_customer_count,
                    cancelled_row_count,
                    execution_seconds,
                    status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """
            with conn.cursor() as cur:
                cur.execute(
                    insert_log_sql,
                    (
                        files_processed,
                        metrics["raw_row_count"],
                        metrics["valid_row_count"],
                        metrics["quarantined_row_count"],
                        metrics["duplicate_row_count"],
                        metrics["missing_customer_count"],
                        metrics["cancelled_row_count"],
                        round(execution_seconds, 2),
                        "SUCCESS",
                    ),
                )
            print("[LOAD] Batch audit record written to clean.etl_run_log.")
    finally:
        conn.close()
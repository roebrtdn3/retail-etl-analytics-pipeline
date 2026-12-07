import time
from src.config import RAW_DATA_DIR, SQL_DIR
from src.extract import extract_all_files
from src.transform import transform_retail_data
from src.load import load_to_postgres
 

def run_pipeline():
    start = time.time()
    print("=" * 65)
    print("  AUTOMATED RETAIL DATA ETL & ANALYTICS PIPELINE")
    print("=" * 65)
 
    raw_df, files_processed = extract_all_files(RAW_DATA_DIR)
    clean_df, quarantine_df, metrics = transform_retail_data(raw_df)
 
    elapsed = time.time() - start
    load_to_postgres(
        clean_df=clean_df,
        quarantine_df=quarantine_df,
        metrics=metrics,
        files_processed=files_processed,
        execution_seconds=elapsed,
        ddl_path=SQL_DIR / "01_ddl_schemas.sql",
        marts_path=SQL_DIR / "02_analytics_marts.sql",
    )
 
    total_time = time.time() - start
    print(f"\n[COMPLETE] End-to-end pipeline finished in {total_time:.2f} seconds.")
 
 
if __name__ == "__main__":
    run_pipeline()
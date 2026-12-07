from pathlib import Path
import pandas as pd

COLUMN_ALIASES = { #verify with profile_data
    "invoice": "invoice_no",
    "invoiceno": "invoice_no",
    "stockcode": "stock_code",
    "description": "description",
    "quantity": "quantity",
    "invoicedate": "invoice_date",
    "price": "unit_price",
    "unitprice": "unit_price",
    "customer id": "customer_id",
    "customerid": "customer_id",
    "country": "country",
}

def _standardize_columns(df: pd.DataFrame): #to lower and remove spaces 
    renamed = {}
    for col in df.columns:
        key = str(col).strip().lower()
        renamed[col] = COLUMN_ALIASES.get(key, key.replace(" ", "_"))
    return df.rename(columns=renamed)

def extract_all_files(raw_dir: Path):
    supported_files = sorted(
        [p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() in {".xlsx",
        ".xls", ".csv"}]
    )
    
    if not supported_files: 
        raise FileNotFoundError(f"No .xlsx or .csv files found in {raw_dir}")
    
    frames: list[pd.DataFrame] = []
    for file_path in supported_files:
        ext = file_path.suffix.lower()
        if ext in {".xlsx", ".xls"}:
            print(f"[EXTRACT] Reading Excel workbook: {file_path.name}...")
            sheets = pd.read_excel(file_path, sheet_name=None, engine="openpyxl", dtype={"Invoice": str, "StockCode": str})
        
            for sheet_name, sheet_df in sheets.items():
                sheet_df = _standardize_columns(sheet_df)
                sheet_df["source_file"] = file_path.name
                sheet_df["source_sheet"] = sheet_name
                frames.append(sheet_df)
                print(f" -> Sheet '{sheet_name}': {len(sheet_df):,} rows")
        
        elif ext == ".csv": #sheet 2 of excel file 
            print(f"[EXTRACT] Reading CSV file: {file_path.name}...")
            csv_df = pd.read_csv(file_path, dtype=str, low_memory=False)
            csv_df = _standardize_columns(csv_df)
            csv_df["source_file"] = file_path.name
            csv_df["source_sheet"] = "CSV"
            frames.append(csv_df)
            print(f" -> {len(csv_df):,} rows")
            
    raw_df = pd.concat(frames, ignore_index=True)
    print(f"[EXTRACT] Total raw rows extracted across {len(supported_files)} file(s): {len(raw_df):,}")
    return raw_df, len(supported_files)

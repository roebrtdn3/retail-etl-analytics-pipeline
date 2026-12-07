import pandas as pd

FILE_PATH = "data/raw/online_retail_II.xlsx"
print("Loading workbook...")
sheets = pd.read_excel(
    FILE_PATH,
    sheet_name=None,
    dtype={"Invoice": str, "StockCode": str},
)

#sheets & cols
print("\nSheet Names & Columns:")
for name, sheet_df in sheets.items():
    print(f"{name}: {len(sheet_df):,} rows | {list(sheet_df.columns)}")

#total rows
df = pd.concat(sheets.values(), ignore_index=True)
print(f"\nTotal combined rows: {len(df):,}")

print("\nSample Rows:")
print(df.head(3))

#cancelled invoices
is_cancelled = df["Invoice"].str.startswith("C", na=False)
print(f"\nCancelled Invoices Count: {is_cancelled.sum():,}")

#missing customer IDs
missing_cust = df["Customer ID"].isna()
print(
    f"Missing Customer IDs "
    f"\nCount: {missing_cust.sum():,} ({missing_cust.mean():.2%})"
)

#wrong prices and quantities
bad_price = (df["Price"] <= 0).sum()
bad_qty = ((df["Quantity"] <= 0) & (~is_cancelled)).sum()
print(
    f"\nNon-Positive Prices & Bad Quantities"
    f"\nPrice <= 0: {bad_price:,}"
    f"\nQuantity <= 0 (non-cancelled): {bad_qty:,}"
)

#non-product fee codes (alphabetic StockCodes)
alpha_codes = df[df["StockCode"].str.isalpha() == True]["StockCode"].value_counts().head(10)
print(f"\nTop Alphabetic StockCodes (Non-Product Fees)\n{alpha_codes}")

#dupe rows count
exact_dupes = df.duplicated().sum()
print(f"\nExact Duplicate Rows Count: {exact_dupes:,}")
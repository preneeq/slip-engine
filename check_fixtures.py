"""Shows what the free fixtures list currently contains, so we can see which dates and leagues have games."""
import data_csv

df = data_csv._csv(data_csv.BASE + "/fixtures.csv", 0)       # 0 = always download a fresh copy
if df is None or "Date" not in df.columns:
    print("Could not download or read the fixtures list. Copy any message above and send it to me.")
    raise SystemExit
df["d"] = data_csv._dates(df["Date"]).dt.date
print("Rows in fixtures list:", len(df))
print("Dates with games:", [str(x) for x in sorted(set(df["d"].dropna()))])
print("Leagues (code: games):", df["Div"].value_counts().to_dict() if "Div" in df.columns else "no Div column")
print("Columns:", list(df.columns)[:14])
print(df.drop(columns=["d"]).head(3).to_string())

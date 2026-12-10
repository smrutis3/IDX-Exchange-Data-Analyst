"""
Weeks 8-10 - Expected values for competitive_analysis.twbx
IDX Exchange MLS Analytics Internship

Handbook (Weeks 8-10) asks competitive_analysis.twbx for, January 2024 through the latest month:
  - Top 100 listing agents by sales volume and units
  - Top 100 listing offices by sales volume and units (filterable by city, county, zip, PropertySubType)
  - Zip code heat map of median close prices (filterable by month, city, county, zip, PropertySubType)
  - Zip code heat map of homes sold (same filters)
  - plus one competitive dashboard of our own design ("Brokerage positioning")

The workbook is built by hand in Tableau, so this script computes the same numbers in pandas from the
same file Tableau reads (tableau/tableau_sold.csv). Compare each Tableau view against these tables
before publishing.

Rules (same as tableau/README_tableau.txt)
  units          COUNT of sold rows - every closed sale, including typo-price rows
  sales volume   SUM(sales_volume_price) - ClosePrice with the ~118 price_entry_error_flag typos blanked
  rankings       exclude list_agent_clean = 'Unknown' and list_office_clean in
                 ('Non-member / Out of Area', 'Unknown') - placeholders, not agents or brokerages
  zip median     include_in_analysis = True rows (typical market), zips with >= MIN_SALES sales
  zip homes sold all rows
  zip maps       zip_county_match = True (drops 'Unknown' zips and ~258 zip typos far outside their county)

Input : tableau/tableau_sold.csv
Output: csv/competitive_top100_agents.csv, csv/competitive_top100_offices.csv,
        csv/competitive_zip_summary.csv, csv/competitive_office_positioning.csv
        (csv/ is git-ignored: these files contain agent and office names from confidential MLS data)
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "tableau" / "tableau_sold.csv"
OUT = ROOT / "csv"
pd.set_option("display.width", 200, "display.max_columns", 20, "display.max_colwidth", 45)

PLACEHOLDER_OFFICES = ["Non-member / Out of Area", "Unknown"]
MIN_SALES = 10          # minimum sales for a zip median to be shown on the price heat map
CHECK_COUNTY = "Orange"  # a filtered check: Tableau's Top 100 must recompute inside this county


def banner(t):
    print(f"\n{'=' * 78}\n{t}\n{'=' * 78}")


def leaderboard(df, key, exclude):
    d = df[~df[key].isin(exclude)]
    g = d.groupby(key).agg(units=("ListingKey", "size"),
                           sales_volume=("sales_volume_price", "sum"),
                           median_close_price=("sales_volume_price", "median"))
    g["rank_volume"] = g["sales_volume"].rank(ascending=False, method="min").astype(int)
    g["rank_units"] = g["units"].rank(ascending=False, method="min").astype(int)
    return g


def show(g, by, n=10):
    t = g.sort_values(by, ascending=False).head(n).copy()
    t["sales_volume"] = (t["sales_volume"] / 1e6).round(1)
    t = t.rename(columns={"sales_volume": "volume_$M"})
    print(t.to_string())


def top100(g, name):
    """Union of the top 100 by volume and the top 100 by units (the Rank By switch shows either)."""
    keep = g[(g["rank_volume"] <= 100) | (g["rank_units"] <= 100)].sort_values("rank_volume")
    keep.to_csv(OUT / f"competitive_top100_{name}.csv")
    v100 = g.sort_values("sales_volume", ascending=False).iloc[99]
    u100 = g.sort_values("units", ascending=False).iloc[99]
    print(f"\n#100 by volume: {v100.name} ${v100.sales_volume / 1e6:,.1f}M   "
          f"#100 by units: {u100.name} {int(u100.units)} sales")
    ties = (g["units"] == u100.units).sum()
    if ties > 1:
        print(f"note: {ties} {name} have exactly {int(u100.units)} units, so Tableau's Top 100 by units can "
              f"show more or fewer than 100 rows at the cut-off (ties)")
    return keep


def main():
    s = pd.read_csv(SRC, dtype={"zip5": "string"}, low_memory=False)
    banner("SOURCE CHECK")
    print(f"rows: {len(s):,}  months: {s.close_yrmo.min()} - {s.close_yrmo.max()}")
    print(f"price_entry_error_flag rows: {int(s.price_entry_error_flag.sum())}   "
          f"volume all rows ${s.ClosePrice.sum() / 1e9:,.1f}B -> clean ${s.sales_volume_price.sum() / 1e9:,.1f}B")
    print(f"placeholder rows - agent 'Unknown': {(s.list_agent_clean == 'Unknown').sum()}   "
          f"office placeholders: {s.list_office_clean.isin(PLACEHOLDER_OFFICES).sum()}")

    # --- 2.1 agents -------------------------------------------------------------------------------
    banner("2.1 TOP 100 LISTING AGENTS (all of California in the data)")
    agents = leaderboard(s, "list_agent_clean", ["Unknown"])
    print(f"distinct agents: {len(agents):,}\n\nTop 10 by sales volume:")
    show(agents, "sales_volume")
    print("\nTop 10 by units:")
    show(agents, "units")
    top100(agents, "agents")
    raw = s[s.list_agent_clean != "Unknown"].groupby("list_agent_clean")["ClosePrice"].sum().nlargest(100)
    clean = agents["sales_volume"].nlargest(100)
    print(f"agents in the raw-ClosePrice top 100 that are NOT in the clean top 100: "
          f"{len(set(raw.index) - set(clean.index))} (why sales_volume_price is used)")

    # --- 2.2 offices ------------------------------------------------------------------------------
    banner("2.2 TOP 100 LISTING OFFICES")
    offices = leaderboard(s, "list_office_clean", PLACEHOLDER_OFFICES)
    print(f"distinct offices: {len(offices):,}\n\nTop 10 by sales volume:")
    show(offices, "sales_volume")
    print("\nTop 10 by units:")
    show(offices, "units")
    top100(offices, "offices")

    banner(f"FILTER CHECK - CountyOrParish = {CHECK_COUNTY} (Top 100 must recompute; context filters)")
    oc = s[s.CountyOrParish == CHECK_COUNTY]
    print(f"{CHECK_COUNTY} sales: {len(oc):,}\n\nTop 5 offices by volume:")
    show(leaderboard(oc, "list_office_clean", PLACEHOLDER_OFFICES), "sales_volume", 5)
    print("\nTop 5 agents by volume:")
    show(leaderboard(oc, "list_agent_clean", ["Unknown"]), "sales_volume", 5)

    # --- 2.3 / 2.4 zip heat maps ------------------------------------------------------------------
    banner("2.3 / 2.4 ZIP HEAT MAPS")
    z = s[s.zip_county_match]
    sold = z.groupby("zip5").size().rename("homes_sold")
    typ = z[z.include_in_analysis].groupby("zip5").agg(typical_sales=("ListingKey", "size"),
                                                         median_close_price=("ClosePrice", "median"),
                                                         median_price_per_sqft=("price_per_sqft", "median"))
    zips = pd.concat([sold, typ], axis=1)
    zips["shown_on_price_map"] = zips["typical_sales"].fillna(0) >= MIN_SALES
    zips.to_csv(OUT / "competitive_zip_summary.csv")
    shown = zips[zips.shown_on_price_map]
    print(f"zips with sales: {len(zips):,}   zips with >= {MIN_SALES} typical-market sales (price map): {len(shown):,}")
    print(f"homes-sold map total: {int(zips.homes_sold.sum()):,} (= {len(s):,} minus {int((~s.zip_county_match).sum())} "
          f"zip_county_match = False rows)")
    ocz = z[z.CountyOrParish == CHECK_COUNTY]
    print(f"County = {CHECK_COUNTY}: {ocz.zip5.nunique()} zips, {len(ocz):,} homes sold on the map")
    print("\nMost homes sold:")
    print(zips.homes_sold.nlargest(5).to_string())
    p5, p95 = shown.median_close_price.quantile([0.05, 0.95])
    print(f"\nzip median close price: min ${shown.median_close_price.min():,.0f}  5th pct ${p5:,.0f}  "
          f"95th pct ${p95:,.0f}  max ${shown.median_close_price.max():,.0f}")
    print("(use roughly the 5th-95th percentile as the color range so a few $5M+ zips do not wash out the map)")
    print("\nHighest zip medians (>= 10 sales):")
    print(shown.median_close_price.nlargest(5).to_string())

    # --- 2.5 own design ---------------------------------------------------------------------------
    banner("2.5 BROKERAGE POSITIONING - top 25 offices by units")
    pos = s[~s.list_office_clean.isin(PLACEHOLDER_OFFICES)].groupby("list_office_clean").agg(
        units=("ListingKey", "size"),
        sales_volume=("sales_volume_price", "sum"),
        median_close_price=("sales_volume_price", "median"),
        median_days_on_market=("days_on_market", "median"),
    ).nlargest(25, "units")
    ratio = (s[s.include_in_analysis].groupby("list_office_clean")["close_to_original_list_ratio"].mean()
             .rename("avg_close_to_orig_list_typical"))
    pos = pos.join(ratio)
    pos.to_csv(OUT / "competitive_office_positioning.csv")
    t = pos.copy()
    t["sales_volume"] = (t["sales_volume"] / 1e6).round(0)
    print(t.rename(columns={"sales_volume": "volume_$M"}).round(3).to_string())

    banner("DONE")
    print("Wrote csv/competitive_top100_agents.csv, competitive_top100_offices.csv, "
          "competitive_zip_summary.csv, competitive_office_positioning.csv")


if __name__ == "__main__":
    main()

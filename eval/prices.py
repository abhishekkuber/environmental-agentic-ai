"""The price book for cost per run (Phase 4 C1; D-099; brief §3.12 Performance and cost, §5.1 cost model).

WHAT: `python -m eval.prices --refresh` fetches today's list prices for every meter a UC1 run uses from the public
      Azure Retail Prices API (https://prices.azure.com/api/retail/prices; no sign-in, no account data sent) and
      writes eval/prices.yaml: per meter the region, the meter name, the unit, the price per ONE unit (per token,
      page, query, text record or day) and the date fetched. `load()` reads that file.
      Meters (each the SKU and region we deployed, 02 Environment and Setup Log):
        chat-small   gpt-4.1-mini, Global Standard, South India: input, cached input, output tokens
        chat-large   gpt-5-mini, Global Standard, South India: input, cached input, output tokens (not used by the
                     agents today, D-082 update; priced for the "what if" lever)
        embedding    text-embedding-3-large, South India (the price list shows only the Data Zone meter; used as an
                     upper bound)
        Document Intelligence (Central India, D-042): pre-built pages (prebuilt-layout) and the add-on per page
                     (key-value pairs)
        semantic ranker (Central India, D-047): queries; the first 1,000 a month are free
        Prompt Shields (South India): Standard text records (1 record = up to 1,000 characters); F0 today is free
        Container Registry Basic (South India): per day, the one fixed cost that runs whatever happens
WHY:  D-099 keeps prices out of the runtime (they go stale). Cost per run is worked out in the evaluation from the
      run's recorded facts and a dated, versioned price book, so every cost figure says which prices it used.
      List prices: no discounts, no free grants (the free tiers are applied in eval/cost_model.py, shown apart).
TESTS: tests/test_cost_model.py: `normalise` turns "1K"/"1M"/"1/Day" units into a price per one unit; `load` reads
      the committed file and every meter the cost model needs is present with a positive price (fixed and free
      ones excepted). `--refresh` itself calls the internet: no automated test; the file it wrote is committed.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "eval" / "prices.yaml"
API = "https://prices.azure.com/api/retail/prices"

# key: (region, productName, meterName, what one unit is)
METERS = {
    "chat-small.input":         ("southindia", "Azure OpenAI", "gpt 4.1 mini Inp glbl Tokens", "token"),
    "chat-small.cached_input":  ("southindia", "Azure OpenAI", "gpt 4.1 mini cached Inp glbl Tokens", "token"),
    "chat-small.output":        ("southindia", "Azure OpenAI", "gpt 4.1 mini Outp glbl Tokens", "token"),
    "chat-large.input":         ("southindia", "Azure OpenAI GPT5", "GPT 5 Mini Inpt Glbl 1M Tokens", "token"),
    "chat-large.cached_input":  ("southindia", "Azure OpenAI GPT5", "GPT 5 Mini cchd Inpt Glbl 1M Tokens", "token"),
    "chat-large.output":        ("southindia", "Azure OpenAI GPT5", "GPT 5 Mini outpt Glbl 1M Tokens", "token"),
    "embedding.input":          ("southindia", "Azure OpenAI Embedding", "text embedding 3 large DZ Tokens", "token"),
    "docintel.layout_page":     ("centralindia", "Azure Document Intelligence", "S0 Pre-built Pages", "page"),
    "docintel.addon_page":      ("centralindia", "Azure Document Intelligence", "S0 Add-on for Pages", "page"),
    "search.semantic_query":    ("centralindia", "Azure AI Search", "Semantic Ranker queries", "query"),
    "shields.text_record":      ("southindia", "Content Safety", "Standard Text Records", "record"),
    "acr.basic_day":            ("southindia", "Container Registry", "Basic Registry Unit", "day"),
}
FREE = {"search.semantic_query": {"free_per_month": 1000},          # Free semantic plan on our search service
        "shields.text_record": {"tier_now": "F0", "free_per_month": 5000}}   # F0 today; S0 price is the list price


def normalise(unit: str, price: float) -> float:
    """Price per ONE unit from the API's unit of measure ('1K', '1M', '1/Day', '1')."""
    u = unit.strip().upper()
    if u.startswith("1M"):
        return price / 1_000_000
    if u.startswith("1K"):
        return price / 1_000
    return price                                              # '1', '1/Day', '1 Hour'


def fetch() -> dict:
    import requests
    out = {}
    for key, (region, product, meter, unit) in METERS.items():
        flt = f"armRegionName eq '{region}' and productName eq '{product}' and meterName eq '{meter}'"
        items = [i for i in requests.get(API, params={"$filter": flt}, timeout=60).json().get("Items", [])
                 if i.get("type") == "Consumption" and float(i.get("tierMinimumUnits") or 0) == 0]
        if not items:
            raise SystemExit(f"no price for {key}: {flt}")
        i = items[0]
        out[key] = {"region": region, "product": product, "meter": meter, "unit": unit,
                    "api_unit": i["unitOfMeasure"], "api_price": i["retailPrice"], "currency": i["currencyCode"],
                    "per_unit": normalise(i["unitOfMeasure"], i["retailPrice"]), **FREE.get(key, {})}
    return out


def load(path: Path = BOOK) -> dict:
    return yaml.safe_load(path.read_text())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fetch the price book from the Azure Retail Prices API.")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    if not a.refresh:
        book = load()
        print(f"prices fetched {book['fetched']}: {len(book['meters'])} meters")
        return 0
    book = {"fetched": date.today().isoformat(), "source": API, "note":
            "List prices in USD, no discounts. Generated by `python -m eval.prices --refresh`; do not edit by hand. "
            "Exercise content: fictional data.", "meters": fetch()}
    BOOK.write_text(yaml.safe_dump(book, sort_keys=False, width=120))
    for k, m in book["meters"].items():
        print(f"  {k:<24} {m['api_price']:>10} per {m['api_unit']:<6} → {m['per_unit']:.10f} per {m['unit']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

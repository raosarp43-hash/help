#!/usr/bin/env python3
"""Find Magnit stores in a city where a product costs less than a threshold.

Uses the public magnit.ru web gateway (the same API the site calls).
Standard library only.

Example:
    python3 find_cheap_stores.py --product 1919991368 --max-price 96
"""
import argparse
import gzip
import json
import sys
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

BASE = "https://magnit.ru/webgate"
ROSTOV_FIAS = "c1cfe4b9-f7c2-423c-abfa-6ed1c05a15c5"  # Ростов-на-Дону
GROCERY_TYPES = {"MM": 1, "GM": 2, "ME": 1, "MC": 1, "DG": 1}  # storeTypeV2 -> storetype
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120 Safari/537.36",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "X-Device-Platform": "Web",
    "X-Platform-Version": "Linux",
    "X-Device-ID": str(uuid.uuid4()),
    "X-Device-Tag": "disabled",
    "X-App-Version": "1",
    "X-Client-Name": "magnit",
}


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=HEADERS,
                                 method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        return {"error": e.code, "message": e.read().decode(errors="replace")[:200]}


def city_stores(fias):
    stores, offset = [], 0
    while True:
        d = call("/v1/stores-facade/search/detail", {
            "filters": {"cityFIASID": fias},
            "pagination": {"offset": offset, "size": 50},
            "sorting": {"sortBy": "SORT_BY_CITY", "sortType": "SORT_TYPE_ASC"},
        })
        stores += d.get("data", [])
        offset += 50
        if not d.get("data") or offset >= d.get("totalCount", 0):
            break
    seen, uniq = set(), []
    for s in stores:
        code = s["externalId"]["storeCode"]
        if code not in seen:
            seen.add(code)
            uniq.append(s)
    return uniq


def product_in_store(product, store):
    code = store["externalId"]["storeCode"]
    st = GROCERY_TYPES[store["storeTypeV2"]]
    d = call(f"/v2/goods/{product}/stores/{code}?storetype={st}&catalogtype=1")
    promo = d.get("promotion") or {}
    return {
        "storeCode": code,
        "storeType": store["storeTypeV2"],
        "address": store["address"],
        "price": (d.get("price") or 0) / 100,
        "oldPrice": (promo.get("oldPrice") or 0) / 100,
        "discountPercent": promo.get("discountPercent"),
        "promoEnd": promo.get("endDate"),
        "isMissing": d.get("isMissing"),
        "name": d.get("name"),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--product", default="1919991368")
    p.add_argument("--max-price", type=float, default=96.0)
    p.add_argument("--city-fias", default=ROSTOV_FIAS)
    p.add_argument("--json", help="write all store results to this file")
    a = p.parse_args()

    stores = [s for s in city_stores(a.city_fias) if s["storeTypeV2"] in GROCERY_TYPES]
    with ThreadPoolExecutor(12) as ex:
        res = list(ex.map(lambda s: product_in_store(a.product, s), stores))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)

    hits = sorted((r for r in res if r["price"] and not r["isMissing"]
                   and r["price"] < a.max_price), key=lambda r: r["price"])
    name = next((r["name"] for r in res if r["name"]), a.product)
    print(f"{name}: checked {len(res)} stores, "
          f"{sum(1 for r in res if r['price'] and not r['isMissing'])} in stock, "
          f"{len(hits)} below {a.max_price} ₽")
    for r in hits:
        print(f"{r['price']:.2f} ₽ (было {r['oldPrice']:.2f}, -{r['discountPercent']}%, "
              f"до {r['promoEnd']}) | {r['storeCode']} | {r['address']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Печатает магазины «Магнит» в Ростове-на-Дону с ценой товара ниже 96 ₽."""

import concurrent.futures
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://magnit.ru/webgate"
PRODUCT_ID = "1919991368"
ROSTOV_ON_DON_FIAS = "c1cfe4b9-f7c2-423c-abfa-6ed1c05a15c5"
PRICE_THRESHOLD_KOPECKS = 96 * 100
NO_RESULTS_MESSAGE = "магазинов с ценой ниже 96 ₽ не найдено"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
HEADERS = {
    "Accept": "application/json",
    "Accept-Encoding": "gzip",
    "User-Agent": USER_AGENT,
    "X-Client-Name": "magnit",
    "X-Device-Platform": "Web",
    "X-App-Version": "2026.12.16-12.7",
}

STORE_TYPE_LABELS = {
    "MM": "Магнит",
    "MM_MINI": "Магнит Мини",
    "GM": "Магнит Семейный",
    "ME": "Магнит Экстра",
    "MA": "Магнит Аптека",
    "MC": "Моя цена",
    "MO": "Магнит Опт",
    "MT": "Магнит Мастер",
    "DG": "Магнит Косметик",
    "DG_DARKSTORE": "М.Косметик Больше",
    "DARKSTORE": "Магнит Мигом",
    "V1": "В1 дискаунтер",
    "ZARYAD": "Заряд",
}


def _request_json(url, method="GET", payload=None, timeout=30, attempts=3):
    data = None
    headers = dict(HEADERS)
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    last_error = None
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                raise RuntimeError(f"HTTP {exc.code} для {url}") from exc
            last_error = exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = exc
        if attempt < attempts:
            time.sleep(attempt)
    raise RuntimeError(f"Не удалось запросить {url}: {last_error}")


def fetch_magnit_stores(city_fias=ROSTOV_ON_DON_FIAS, page_size=500):
    """Возвращает активные магазины OWNER_MAGNIT в указанном городе."""
    url = f"{API_BASE}/v1/stores-facade/search/detail"
    stores = {}
    offset = 0
    while True:
        payload = {
            "filters": {"cityFiasID": city_fias},
            "pagination": {"offset": offset, "size": page_size},
        }
        response = _request_json(url, method="POST", payload=payload)
        batch = response.get("data") or []
        total = response.get("totalCount") or 0
        for store in batch:
            external_id = store.get("externalId") or {}
            store_code = external_id.get("storeCode")
            if external_id.get("owner") != "OWNER_MAGNIT":
                continue
            if not store.get("isActive"):
                continue
            if store.get("cityFiasId") != city_fias:
                continue
            if not store_code or store_code in stores:
                continue
            stores[store_code] = store
        offset += len(batch)
        if not batch or offset >= total:
            break
    return list(stores.values())


def fetch_price_kopecks(store_code):
    """Возвращает цену товара в магазине в копейках или None, если цены нет."""
    query = urllib.parse.urlencode({"storetype": "1", "catalogtype": "1"})
    url = f"{API_BASE}/v2/goods/{PRODUCT_ID}/stores/{urllib.parse.quote(str(store_code))}?{query}"
    data = _request_json(url)
    if not isinstance(data, dict):
        return None
    if data.get("id") not in (None, PRODUCT_ID):
        return None
    if data.get("isMissing") is True:
        return None
    price = data.get("price")
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        return None
    return price


def store_display_name(store):
    store_code = (store.get("externalId") or {}).get("storeCode", "")
    label = STORE_TYPE_LABELS.get(store.get("storeTypeV2"), "Магнит")
    return f"{label} (код {store_code})"


def format_price(price_kopecks):
    return f"{price_kopecks // 100}.{price_kopecks % 100:02d} ₽"


def collect_cheap_stores(stores, price_fetcher=None, threshold=PRICE_THRESHOLD_KOPECKS):
    """Возвращает (подходящие магазины, ошибки получения цены)."""
    if price_fetcher is None:
        price_fetcher = fetch_price_kopecks

    def get_price(store):
        store_code = (store.get("externalId") or {}).get("storeCode")
        try:
            return store_code, price_fetcher(store_code), None
        except Exception as exc:  # noqa: BLE001 - один магазин не должен ронять весь список
            return store_code, None, exc

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(get_price, stores))

    prices = {}
    failures = []
    for store_code, price, error in outcomes:
        if error is not None:
            failures.append((store_code, error))
        else:
            prices[store_code] = price

    result = []
    for store in stores:
        store_code = (store.get("externalId") or {}).get("storeCode")
        price = prices.get(store_code)
        if isinstance(price, int) and not isinstance(price, bool) and 0 < price < threshold:
            result.append((store, price))
    result.sort(key=lambda item: (item[1], item[0].get("address") or ""))
    return result, failures


def main():
    try:
        stores = fetch_magnit_stores()
        cheap_stores, failures = collect_cheap_stores(stores)
    except Exception as exc:  # noqa: BLE001 - показываем пользователю понятную ошибку
        print(f"Ошибка: {exc}. Проверьте доступность magnit.ru и повторите запуск.", file=sys.stderr)
        return 1

    for store, price in cheap_stores:
        name = store_display_name(store)
        address = store.get("address") or ""
        print(f"{name} — {address} — {format_price(price)}")

    if failures:
        for store_code, exc in failures:
            print(f"Ошибка: не удалось получить цену для магазина {store_code}: {exc}", file=sys.stderr)
        print(
            f"Ошибка: не удалось проверить цены в {len(failures)} из {len(stores)} магазинов; "
            "список неполный. Проверьте доступность magnit.ru и повторите запуск.",
            file=sys.stderr,
        )
        return 1

    if not cheap_stores:
        print(NO_RESULTS_MESSAGE)
    return 0


if __name__ == "__main__":
    sys.exit(main())

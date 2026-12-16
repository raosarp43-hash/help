import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import magnit_stores as ms


def make_store(code, store_type="MM", address="Ростовская обл, г Ростов-на-Дону, ул Тестовая, д 1",
               owner="OWNER_MAGNIT", active=True, city_fias=ms.ROSTOV_ON_DON_FIAS):
    return {
        "address": address,
        "cityFiasId": city_fias,
        "externalId": {"owner": owner, "storeCode": code},
        "isActive": active,
        "storeType": f"STORE_TYPE_{store_type}",
        "storeTypeV2": store_type,
    }


class MagnitStoresTests(unittest.TestCase):
    def test_fetch_magnit_stores_filters_owner_city_and_active(self):
        payload = {
            "totalCount": 4,
            "data": [
                make_store("610720"),
                make_store("rte-1", owner="OWNER_RTE"),
                make_store("610721", active=False),
                make_store("other-city", city_fias="other-fias"),
            ],
        }
        with mock.patch.object(ms, "_request_json", return_value=payload) as request:
            stores = ms.fetch_magnit_stores()
        self.assertEqual([s["externalId"]["storeCode"] for s in stores], ["610720"])
        args, kwargs = request.call_args
        self.assertIn("/v1/stores-facade/search/detail", args[0])
        self.assertEqual(kwargs["payload"]["filters"]["cityFiasID"], ms.ROSTOV_ON_DON_FIAS)

    def test_fetch_price_requires_available_positive_price(self):
        with mock.patch.object(ms, "_request_json", return_value={"id": ms.PRODUCT_ID, "price": 9499, "isMissing": False}):
            self.assertEqual(ms.fetch_price_kopecks("610720"), 9499)
        with mock.patch.object(ms, "_request_json", return_value={"id": ms.PRODUCT_ID, "price": 9499, "isMissing": True}):
            self.assertIsNone(ms.fetch_price_kopecks("610720"))
        with mock.patch.object(ms, "_request_json", return_value={"id": ms.PRODUCT_ID, "price": 0, "isMissing": False}):
            self.assertIsNone(ms.fetch_price_kopecks("610720"))

    def test_collect_cheap_stores_strictly_below_96_rubles(self):
        stores = [
            make_store("9499"),
            make_store("9600"),
            make_store("9601"),
            make_store("zero"),
            make_store("missing"),
        ]
        prices = {"9499": 9499, "9600": 9600, "9601": 9601, "zero": 0, "missing": None}
        cheap, failures = ms.collect_cheap_stores(stores, price_fetcher=lambda code: prices[code])
        self.assertEqual([(s["externalId"]["storeCode"], p) for s, p in cheap], [("9499", 9499)])
        self.assertEqual(failures, [])

    def test_main_prints_required_format(self):
        store = make_store("610720", address="Ростовская обл, г Ростов-на-Дону, ул Металлургическая, д 15")
        with mock.patch.object(ms, "fetch_magnit_stores", return_value=[store]), \
             mock.patch.object(ms, "fetch_price_kopecks", return_value=9499):
            out = io.StringIO()
            with redirect_stdout(out):
                code = ms.main()
        self.assertEqual(code, 0)
        self.assertEqual(
            out.getvalue().strip(),
            "Магнит (код 610720) — Ростовская обл, г Ростов-на-Дону, ул Металлургическая, д 15 — 94.99 ₽",
        )

    def test_collect_cheap_stores_isolates_price_fetch_failures(self):
        stores = [make_store("one"), make_store("two"), make_store("three")]
        prices = {"one": 9499, "two": 9600, "three": 9499}

        def price_fetcher(code):
            if code == "three":
                raise RuntimeError("HTTP 429")
            return prices[code]

        cheap, failures = ms.collect_cheap_stores(stores, price_fetcher=price_fetcher)
        self.assertEqual([(s["externalId"]["storeCode"], p) for s, p in cheap], [("one", 9499)])
        self.assertEqual([(code, str(exc)) for code, exc in failures], [("three", "HTTP 429")])

    def test_main_prints_matches_but_fails_when_some_prices_unresolved(self):
        stores = [make_store("610720"), make_store("610721")]
        prices = {"610720": 9499, "610721": 9600}

        def price_fetcher(code):
            if code == "610721":
                raise RuntimeError("connection reset")
            return prices[code]

        with mock.patch.object(ms, "fetch_magnit_stores", return_value=stores), \
             mock.patch.object(ms, "fetch_price_kopecks", side_effect=price_fetcher):
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = ms.main()
        self.assertEqual(code, 1)
        self.assertIn("Магнит (код 610720)", out.getvalue())
        self.assertIn("connection reset", err.getvalue())
        self.assertIn("магазинов", err.getvalue())
        self.assertIn("Проверьте доступность magnit.ru и повторите запуск", err.getvalue())

    def test_main_does_not_print_empty_message_when_all_prices_fail(self):
        store = make_store("610720")
        with mock.patch.object(ms, "fetch_magnit_stores", return_value=[store]), \
             mock.patch.object(ms, "fetch_price_kopecks", side_effect=RuntimeError("API outage")):
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = ms.main()
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("магазинов с ценой ниже 96 ₽ не найдено", out.getvalue())
        self.assertIn("API outage", err.getvalue())

    def test_main_prints_exact_empty_message_when_nothing_below_threshold(self):
        store = make_store("610720")
        with mock.patch.object(ms, "fetch_magnit_stores", return_value=[store]), \
             mock.patch.object(ms, "fetch_price_kopecks", return_value=9600):
            out = io.StringIO()
            with redirect_stdout(out):
                code = ms.main()
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "магазинов с ценой ниже 96 ₽ не найдено")


if __name__ == "__main__":
    unittest.main()

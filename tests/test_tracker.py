import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tracker.alerts import evaluate_alert
from tracker.models import ProductListing
from tracker.notifier import format_telegram_message
from tracker.parsers import (
    parse_amazon_product,
    parse_flipkart_product,
    parse_lenovo_product,
    parse_lenovo_search,
)
from tracker.spec_matcher import matches_target_specs
from tracker.state import load_state, save_state, update_item_state


class SpecMatcherTests(unittest.TestCase):
    def test_combo_a_ryzen7_32gb_1tb(self) -> None:
        title = "Lenovo ThinkBook 16 AMD Ryzen 7 7735HS 32GB RAM 1TB SSD Windows 11"
        self.assertTrue(matches_target_specs(title))

    def test_combo_a_i5_h_32gb_1tb(self) -> None:
        title = "Lenovo ThinkBook Intel Core i5-13420H 32GB DDR5 1TB SSD"
        self.assertTrue(matches_target_specs(title))

    def test_combo_b_core7_h_16gb_512gb(self) -> None:
        title = "Lenovo ThinkPad Intel Core 7 240H 16 GB 512 GB SSD Windows 11"
        self.assertTrue(matches_target_specs(title))

    def test_thinkbook_ryzen7_16gb_512gb(self) -> None:
        title = "Lenovo ThinkBook 16 AMD Ryzen 7 7735HS 16GB RAM 512GB SSD Windows 11"
        self.assertTrue(matches_target_specs(title))

    def test_rejects_u_series_with_16gb(self) -> None:
        title = "Lenovo IdeaPad Intel Core i5-1335U 16GB RAM 512GB SSD"
        self.assertFalse(matches_target_specs(title))

    def test_rejects_intel_i7_u_series_even_on_thinkpad(self) -> None:
        title = "Lenovo ThinkPad Intel Core i7-1355U 16GB RAM 512GB SSD"
        self.assertFalse(matches_target_specs(title))

    def test_accepts_ryzen7_7730u_thinkbook(self) -> None:
        title = "Lenovo ThinkBook 16 AMD Ryzen 7 7730U 16GB RAM 512GB SSD"
        self.assertTrue(matches_target_specs(title))

    def test_accepts_ryzen_ai_7_thinkpad(self) -> None:
        title = "Lenovo ThinkPad E14 AMD Ryzen AI 7 350 16GB RAM 512GB SSD"
        self.assertTrue(matches_target_specs(title))

    def test_ram_ignores_8gb_gpu_vram(self) -> None:
        title = "Lenovo IdeaPad Pro 5 Intel Core i7-13700H 16GB RAM 1TB SSD 8GB RTX 4060"
        self.assertTrue(matches_target_specs(title))

    def test_rejects_refurbished(self) -> None:
        title = "(Refurbished) Lenovo ThinkPad Core i7-13700H 16GB RAM 1TB SSD"
        self.assertFalse(matches_target_specs(title))


class ParserTests(unittest.TestCase):
    def test_parse_amazon_product(self) -> None:
        html = """
        <html><body>
          <span id="productTitle">Lenovo ThinkPad E16 G2 Ryzen 7 7735HS 16GB 512GB</span>
          <div id="corePriceDisplay_desktop_feature_div">
            <span class="a-price-whole">87,999</span>
          </div>
          <div id="availability"><span>In stock</span></div>
        </body></html>
        """
        item = parse_amazon_product(html, "B0TEST1234", "https://www.amazon.in/dp/B0TEST1234")
        self.assertEqual(item.price, 87999)
        self.assertTrue(item.in_stock)
        self.assertIn("ThinkPad E16 G2", item.title)

    def test_parse_flipkart_product(self) -> None:
        html = """
        <html><body>
          <span class="VU-ZEz">Lenovo Intel Core 7 240H 16 GB 512 GB SSD</span>
          <div class="Nx9bqj CxhGGd">₹84,990</div>
        </body></html>
        """
        item = parse_flipkart_product(html, "COMTEST123", "https://www.flipkart.com/p/itm?pid=COMTEST123")
        self.assertEqual(item.price, 84990)
        self.assertTrue(item.in_stock)

    def test_parses_amazon_and_flipkart_bank_offers(self) -> None:
        amz_html = """
        <html><body>
          <span id="productTitle">Lenovo ThinkBook 16</span>
          <div id="corePriceDisplay_desktop_feature_div"><span class="a-price-whole">94,990</span></div>
          <div id="itembox-InstantBankDiscount">Flat INR 6,000 Instant Discount on HDFC Bank Credit Card</div>
        </body></html>
        """
        amz = parse_amazon_product(amz_html, "B0OFFER1", "https://www.amazon.in/dp/B0OFFER1")
        self.assertEqual(amz.offer_discount, 6000)
        self.assertEqual(amz.effective_price, 88990)

        fk_html = """
        <html><body>
          <span class="VU-ZEz">Lenovo ThinkPad Core 7</span>
          <div class="Nx9bqj CxhGGd">₹95,000</div>
          <li class="k9pqOx">Bank Offer: ₹7,500 off on ICICI Bank Credit Card EMI</li>
        </body></html>
        """
        fk = parse_flipkart_product(fk_html, "COMOFFER1", "https://www.flipkart.com/p/itm?pid=COMOFFER1")
        self.assertEqual(fk.offer_discount, 7500)
        self.assertEqual(fk.effective_price, 87500)

    def test_parse_lenovo_product_and_search(self) -> None:
        prod_html = """
        <html><head><title>ThinkBook 16 Gen 9 | Lenovo India</title></head><body>
          <del class="price">₹2,03,601</del>
          <p class="final-price">₹94,976</p>
          <div class="coupon-box">Use eCoupon SAVE5000 for ₹5,000 off</div>
        </body></html>
        """
        item = parse_lenovo_product(prod_html, "21UTCTO1WWIN1", "https://www.lenovo.com/in/en/p/test/21utcto1wwin1")
        self.assertEqual(item.price, 94976)
        self.assertEqual(item.offer_discount, 5000)
        self.assertEqual(item.effective_price, 89976)

        search_html = """
        <ul><li class="product_item">
          <a href="/in/en/p/laptops/thinkbook/21utcto1wwin1">Link</a>
          <div class="product_title">ThinkBook 16 Gen 9</div>
          <div class="price-stack">
            <del class="price">₹2,03,601</del>
            <span class="price-title">₹94,976</span>
            AMD Ryzen™ 7 250 Processor 16 GB DDR5 512 GB SSD
          </div>
        </li></ul>
        """
        results = parse_lenovo_search(search_html, limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].price, 94976)
        self.assertTrue(matches_target_specs(results[0].title))


class AlertAndStateTests(unittest.TestCase):
    def test_flash_drop_even_when_already_under_90k(self) -> None:
        now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
        prev = {
            "last_price": 87999,
            "lowest_price": 80254,
            "history": [93710, 88500, 87999],
            "last_notified_at": (now - timedelta(days=2)).isoformat(),
            "last_notified_price": 87999,
        }
        listing = ProductListing(
            item_id="B0TEST1234",
            store="amazon",
            url="https://www.amazon.in/dp/B0TEST1234",
            title="Lenovo ThinkPad E16 G2",
            price=74575,
            in_stock=True,
        )
        alert = evaluate_alert(listing, prev, max_price=90000, now=now)
        self.assertIsNotNone(alert)
        assert alert is not None
        self.assertEqual(alert.current_price, 74575)
        self.assertTrue(any("Flash drop" in r for r in alert.reasons))
        self.assertTrue(any("New tracked low" in r for r in alert.reasons))
        msg = format_telegram_message(alert)
        self.assertIn("FLASH SALE DROP (-15.7%)", msg)

    def test_cooldown_suppresses_same_price_alert(self) -> None:
        now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
        prev = {
            "last_price": 85000,
            "lowest_price": 85000,
            "history": [95000, 85000],
            "last_notified_at": (now - timedelta(hours=2)).isoformat(),
            "last_notified_price": 85000,
        }
        listing = ProductListing(
            item_id="B0TEST1234",
            store="amazon",
            url="https://www.amazon.in/dp/B0TEST1234",
            title="Lenovo ThinkPad E16 G2",
            price=85000,
            in_stock=True,
        )
        alert = evaluate_alert(listing, prev, max_price=90000, cooldown_hours=12, now=now)
        self.assertIsNone(alert)

    def test_bank_offer_triggers_alert_and_note(self) -> None:
        listing = ProductListing(
            item_id="B0OFFER1",
            store="amazon",
            url="https://www.amazon.in/dp/B0OFFER1",
            title="Lenovo ThinkBook 16",
            price=94990,
            in_stock=True,
            offer_discount=6000,
            offer_note="Flat INR 6,000 Instant Discount on HDFC Bank Credit Card",
        )
        alert = evaluate_alert(listing, None, max_price=90000)
        self.assertIsNotNone(alert)
        assert alert is not None
        self.assertEqual(alert.effective_price, 88990)
        msg = format_telegram_message(alert)
        self.assertIn("Effective price with bank/coupon offer", msg)
        self.assertIn("88,990", msg)

    def test_back_in_stock_alert(self) -> None:
        now = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        prev = {
            "last_price": 86990,
            "lowest_price": 86990,
            "in_stock": False,
            "history": [86990],
            "last_notified_at": (now - timedelta(days=2)).isoformat(),
            "last_notified_price": 86990,
        }
        listing = ProductListing(
            item_id="B0H8P8M4VL",
            store="amazon",
            url="https://www.amazon.in/dp/B0H8P8M4VL",
            title="ASUS Vivobook 16",
            price=86990,
            in_stock=True,
        )
        alert = evaluate_alert(listing, prev, max_price=90000, now=now)
        self.assertIsNotNone(alert)
        assert alert is not None
        self.assertTrue(any("Back in stock" in r for r in alert.reasons))

    def test_sweet_spot_tag_under_85k(self) -> None:
        listing = ProductListing(
            item_id="B0SWEET1",
            store="amazon",
            url="https://www.amazon.in/dp/B0SWEET1",
            title="Lenovo ThinkBook 14",
            price=84190,
            in_stock=True,
        )
        alert = evaluate_alert(listing, None, max_price=90000, sweet_spot_price=85000)
        self.assertIsNotNone(alert)
        assert alert is not None
        self.assertTrue(alert.is_sweet_spot)
        msg = format_telegram_message(alert)
        self.assertIn("SWEET SPOT", msg)

    def test_store_filter_skips_other_stores(self) -> None:
        from unittest.mock import patch
        import main as tracker_main

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                "settings:\n  default_max_price: 90000\n"
                "watchlist:\n"
                "  - id: AMZ1\n    url: https://www.amazon.in/dp/AMZ1\n"
                "  - id: FLP1\n    url: https://www.flipkart.com/p/itm?pid=FLP1\n"
                "discovery:\n  enabled: false\n",
                encoding="utf-8",
            )
            state_path = Path(tmp) / "state.json"
            called_urls: list[str] = []

            def fake_fetch(_sess, url, **_kw):
                called_urls.append(url)
                return '<span id="productTitle">Test</span><span class="a-price-whole">80,000</span>'

            with patch.object(tracker_main, "fetch_html", side_effect=fake_fetch):
                tracker_main.run(cfg, state_path, dry_run=True, allowed_stores={"amazon"})

            self.assertEqual(called_urls, ["https://www.amazon.in/dp/AMZ1"])

    def test_rechecks_saved_discovered_item_directly(self) -> None:
        from unittest.mock import patch
        import main as tracker_main

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                "settings:\n  default_max_price: 90000\n  sweet_spot_price: 85000\n"
                "watchlist: []\n"
                "discovery:\n  enabled: true\n  max_price: 90000\n"
                "  max_recheck_discovered: 5\n  queries: []\n",
                encoding="utf-8",
            )
            state_path = Path(tmp) / "state.json"
            save_state(
                state_path,
                {
                    "items": {
                        "B0DISC1": {
                            "title": "Lenovo ThinkBook 14",
                            "url": "https://www.amazon.in/dp/B0DISC1",
                            "store": "amazon",
                            "last_price": 92000,
                            "lowest_price": 92000,
                            "in_stock": True,
                            "is_discovered": True,
                            "history": [92000],
                        }
                    },
                    "meta": {},
                },
            )
            called_urls: list[str] = []

            def fake_fetch(_sess, url, **_kw):
                called_urls.append(url)
                return (
                    '<span id="productTitle">Lenovo ThinkBook 14</span>'
                    '<div id="corePriceDisplay_desktop_feature_div">'
                    '<span class="a-price-whole">74,990</span></div>'
                    '<div id="availability"><span>In stock</span></div>'
                )

            with patch.object(tracker_main, "fetch_html", side_effect=fake_fetch):
                tracker_main.run(cfg, state_path, dry_run=True, allowed_stores={"amazon"})

            self.assertEqual(called_urls, ["https://www.amazon.in/dp/B0DISC1"])
            reloaded = load_state(state_path)
            self.assertEqual(reloaded["items"]["B0DISC1"]["last_price"], 74990)

    def test_state_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            state = load_state(path)
            state["items"]["X1"] = update_item_state(
                None,
                title="Test Laptop",
                url="https://example.com",
                store="amazon",
                price=87999,
                in_stock=True,
                is_discovered=False,
                notified=True,
            )
            save_state(path, state)
            reloaded = load_state(path)
            self.assertEqual(reloaded["items"]["X1"]["last_price"], 87999)
            self.assertEqual(reloaded["items"]["X1"]["lowest_price"], 87999)


if __name__ == "__main__":
    unittest.main()

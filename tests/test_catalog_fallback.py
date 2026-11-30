from deal_engine.catalog_fallback import (
    catalog_age_seconds,
    fallback_catalog_is_usable,
    inventory_from_ui_catalog,
)


def catalog():
    return {
        "schema": "macbid-hunt-ui-v1",
        "generated_epoch_utc": 1000,
        "products": [
            {
                "name": "800W Solar Panel",
                "brand": "Example",
                "category": "Solar",
                "upc": "B0EXAMPLE1",
                "model": "PV800",
                "retail_price": 799,
                "image_url": "https://example.test/panel.jpg",
                "lots": [
                    {
                        "lot_id": "open",
                        "condition": "LIKE NEW",
                        "current_bid": 10,
                        "expected_closing_utc": 2000,
                    },
                    {
                        "lot_id": "closed",
                        "condition": "OPEN BOX",
                        "current_bid": 5,
                        "expected_closing_utc": 900,
                    },
                ],
            }
        ],
    }


def test_catalog_age_uses_published_generation_time():
    assert catalog_age_seconds(catalog(), 1120) == 120


def test_fallback_rehydrates_product_identity_fields_and_drops_closed_lots():
    rows = inventory_from_ui_catalog(catalog(), now_epoch=1100)
    assert len(rows) == 1
    assert rows[0]["lot_id"] == "open"
    assert rows[0]["product_name"] == "800W Solar Panel"
    assert rows[0]["upc"] == "B0EXAMPLE1"
    assert rows[0]["retail_price"] == 799


def test_recent_catalog_is_usable_but_old_catalog_is_rejected():
    assert fallback_catalog_is_usable(
        catalog(), now_epoch=1100, max_age_seconds=3600
    ) == (True, 100)
    assert fallback_catalog_is_usable(
        catalog(), now_epoch=5000, max_age_seconds=3600
    ) == (False, 4000)


def test_wrong_schema_is_not_usable():
    bad = catalog()
    bad["schema"] = "other"
    assert fallback_catalog_is_usable(
        bad, now_epoch=1100, max_age_seconds=3600
    )[0] is False


def test_phone_listing_evidence_is_conservative():
    from deal_engine.phone_evidence import phone_listing_evidence
    a = phone_listing_evidence({"product_name": "Apple iPhone Air", "description": "256GB factory unlocked A3260"})
    assert a["storage_gb"] == 256
    assert a["carrier_lock_claim"] == "unlocked_claim"
    assert a["apple_model_candidates"] == ["A3260"]
    assert a["verified_device_state"] is False
    assert a["imei_status"] == "unknown"
    b = phone_listing_evidence({"product_name": "iPhone Air", "description": "128 GB or 256 GB, not unlocked"})
    assert b["storage_gb"] is None
    assert b["carrier_lock_claim"] == "locked_claim"
    assert phone_listing_evidence({"product_name": "iPhone Air case"}) is None


def test_fallback_keeps_lot_description_and_identity():
    doc = catalog()
    lot = doc["products"][0]["lots"][0]
    lot.update(description="256GB carrier locked", model_number="A1234", asin="B012345678")
    doc["products"][0]["description"] = "Sibling unlocked"
    rows = inventory_from_ui_catalog(doc, now_epoch=1100)
    assert rows[0]["description"] == "256GB carrier locked"
    assert rows[0]["model_number"] == "A1234"
    assert rows[0]["asin"] == "B012345678"
    del lot["description"]
    assert "description" not in inventory_from_ui_catalog(doc, now_epoch=1100)[0]


def test_compact_lot_preserves_description_and_phone_evidence():
    from scripts.macbid_build_ui import compact_lot
    lot = compact_lot({"product_name": "Apple iPhone Air", "description": "256GB unlocked", "model_number": "A1234", "asin": "B012345678"})
    assert lot["description"] == "256GB unlocked"
    assert lot["model_number"] == "A1234"
    assert lot["phone_listing_evidence"]["storage_gb"] == 256


def test_source_description_retains_late_model_and_reports_truncation():
    from deal_engine.phone_evidence import source_description
    text, truncated = source_description("x" * 1000 + " 256GB A1234")
    assert text.endswith("256GB A1234")
    assert not truncated
    assert source_description("x" * 9000) == ("x" * 8192, True)


def test_phone_readback_reports_coverage_and_preserves_individual_lots():
    from deal_engine.phone_evidence import listing_coverage, phone_readback_rows
    lots = [
        {"product_name": "iPhone Air", "lot_id": "2", "description": "256GB unlocked", "expected_closing_utc": 200, "current_bid": 5},
        {"product_name": "iPhone Air", "lot_id": "1", "expected_closing_utc": 100, "current_bid": 7},
        {"product_name": "iPhone Air case", "description": "case"},
    ]
    assert listing_coverage(lots)["phones"]["description_present"] == 1
    rows, total = phone_readback_rows(lots)
    assert total == 2
    assert [r["lot_id"] for r in rows] == ["1", "2"]
    assert rows[0]["phone_listing_evidence"]["storage_gb"] is None
    assert rows[1]["phone_listing_evidence"]["storage_gb"] == 256
    assert "description" not in rows[1]


def test_active_detail_requires_exact_identity_and_labelled_description():
    from deal_engine.active_detail import parse_detail
    from deal_engine.phone_evidence import phone_listing_evidence
    row = {"product_name": "iPhone Air", "auction_number": "SAA2611-29-A1",
           "lot_number": "123A", "inventory_id": "999", "lot_id": "555",
           "macbid_url": "https://www.mac.bid/auction/SAA2611-29-A1/lot/123A"}
    body = "Mac.Bid ID: 999\\nLot Number: SAA2611-29-A1 / 123A\\nDescription\\n256 GB factory unlocked A1234\\nBid History\\n512 GB"
    body = body.replace("\\n", "\n")
    data, reason = parse_detail(row, row["macbid_url"], body, 123)
    assert reason == "description_observed"
    assert data["description"] == "256 GB factory unlocked A1234"
    assert parse_detail(row, row["macbid_url"], body.replace("999", "555"), 123)[0] is None
    assert parse_detail(row, row["macbid_url"], body.replace("Description", "Other"), 123)[0] is None
    row["public_detail_evidence"] = data
    assert phone_listing_evidence(row)["storage_gb"] == 256
    row["description"] = "512GB"
    assert phone_listing_evidence(row)["storage_gb"] is None


def test_active_detail_only_selects_open_exact_candidates():
    from deal_engine.active_detail import candidates
    row = {"product_name": "iPhone Air", "auction_number": "SAA2611-29-A1",
           "lot_number": "123A", "inventory_id": "999",
           "macbid_url": "https://www.mac.bid/auction/SAA2611-29-A1/lot/123A", "expected_closing_utc": 300}
    assert candidates([row, row], 100) == [row]
    assert candidates([row], 400) == []
    assert candidates([{**row, "inventory_id": None}], 100) == []


def test_all_hunt_readback_is_complete_sorted_and_labels_ceiling(tmp_path):
    from deal_engine.hunt_readback import publish
    import json
    catalog = {"generated_epoch_utc": 100, "inventory_source_epoch_utc": 90,
               "hunt_profiles": [{"id":"tablet"}, {"id":"tech"}, {"id":"empty"}],
               "products": [{"identity":"x","name":"Tablet","hunt_ids":["tablet","tech"],
                 "lots":[{"lot_id":"b","expected_closing_utc":300,"provisional_max_bid":20},
                         {"lot_id":"a","expected_closing_utc":200,"verified_max_bid":30,"market_value_authoritative":True}]}]}
    m = publish(catalog,tmp_path)
    assert m["unique_matched_lots"] == 2
    assert len(m["profiles"]) == 3
    rows = json.loads((tmp_path/"hunt-readback/tablet-001.json").read_text())["rows"]
    assert [r["lot_id"] for r in rows] == ["a","b"]
    assert [r["ceiling_basis"] for r in rows] == ["verified_market","provisional_stated_retail"]
    assert m["profiles"][2]["matched_lots"] == 0


def test_hunt_readback_pages_do_not_truncate(tmp_path):
    from deal_engine.hunt_readback import publish
    import json
    catalog={"generated_epoch_utc":100,"hunt_profiles":[{"id":"tech"}],"products":[{"identity":"x","name":"Tablet","hunt_ids":["tech"],"lots":[{"lot_id":str(i),"expected_closing_utc":200+i} for i in range(205)]}]}
    m=publish(catalog,tmp_path)
    assert m["profiles"][0]["matched_lots"] == 205
    assert len(m["profiles"][0]["pages"]) == 3
    assert sum(len(json.loads((tmp_path/"hunt-readback"/p).read_text())["rows"]) for p in m["profiles"][0]["pages"]) == 205

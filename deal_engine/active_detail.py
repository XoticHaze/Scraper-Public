"""Bounded, public, exact-lot detail enrichment. No account state or bid mutation."""
from __future__ import annotations
import re
import time
from urllib.robotparser import RobotFileParser
from deal_engine.historical_reconciliation import canonical_lot_url
from deal_engine.phone_evidence import phone_listing_evidence, source_description

MAX_DETAIL = 8
TIME_BUDGET_SECONDS = 70

def candidates(rows, now):
    selected = {}
    for row in rows:
        evidence = phone_listing_evidence(row)
        if evidence is None or float(row.get("expected_closing_utc") or 0) <= now:
            continue
        url = canonical_lot_url(row)
        if not url or row.get("macbid_url") != url or not re.fullmatch(r"[0-9]{1,20}", str(row.get("inventory_id") or "")):
            continue
        if not row.get("description") or row.get("description_truncated") or evidence["storage_gb"] is None or evidence["carrier_lock_claim"] == "unknown" or not (row.get("model_number") or row.get("model") or evidence["apple_model_candidates"]):
            selected.setdefault(url, row)
    return sorted(selected.values(), key=lambda r: (float(r["expected_closing_utc"]), -float(r.get("retail_price") or 0)))

def parse_detail(row, href, visible_text, observed):
    if href != canonical_lot_url(row) or href != row.get("macbid_url"):
        return None, "url_mismatch"
    inv = str(row.get("inventory_id") or "")
    id_match = re.search(r"Mac\.Bid ID:\s*([0-9][0-9,]{0,20})\b", visible_text, re.I)
    lot = re.search(r"Lot Number:\s*" + re.escape(str(row.get("auction_number"))) + r"\s*/\s*" + re.escape(str(row.get("lot_number"))) + r"\b", visible_text, re.I)
    if not re.fullmatch(r"[0-9]{1,20}", inv) or not id_match or id_match[1].replace(",", "") != inv or not lot:
        return None, "identity_mismatch"
    # Only an explicitly labelled, bounded description section, never whole page text.
    lines = visible_text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.fullmatch(r"(?:product |item |lot )?description\s*:?", line.strip(), re.I)), None)
    if start is None:
        return None, "description_section_missing"
    stop = re.compile(r"^(?:condition|lot number|mac\.bid id|upc|retail price|current bid|bid history|auction details|pickup|shipping|terms|disclaimer|related|similar|recommended|login|sign in|register|contact|reviews|questions|place bid|watchlist|share|report|footer|location|auction closes|auction closed|return policy)(?:\b|:)", re.I)
    captured = []
    for line in lines[start+1:start+41]:
        line = line.strip()
        if not line:
            continue
        if stop.match(line):
            break
        captured.append(line)
    desc, truncated = source_description(" ".join(captured))
    if not desc:
        return None, "description_section_empty"
    return {"source_url": href, "inventory_id": inv, "observed_epoch_utc": observed,
            "description": desc, "description_truncated": truncated,
            "identity_match": "inventory_id_and_auction_lot"}, "description_observed"

def enrich(context, rows, now):
    queue = candidates(rows, now)
    counts = {"eligible": len(queue), "attempted": 0, "description_observed": 0, "statuses": {}}
    def status(name):
        counts["statuses"][name] = counts["statuses"].get(name, 0) + 1
    if not queue:
        return counts
    start = time.monotonic()
    try:
        response = context.request.get("https://www.mac.bid/robots.txt", timeout=8000)
        robots = RobotFileParser()
        if response.status == 404:
            robots.parse([])
        elif response.ok:
            robots.parse(response.text().splitlines())
        else:
            status("robots_unavailable")
            return counts
    except Exception:
        status("robots_unavailable")
        return counts
    page = context.new_page()
    try:
        for row in queue[:MAX_DETAIL]:
            if time.monotonic() - start >= TIME_BUDGET_SECONDS:
                status("budget_exhausted")
                break
            href = row["macbid_url"]
            if not robots.can_fetch("*", href):
                status("robots_disallowed")
                continue
            counts["attempted"] += 1
            try:
                response = page.goto(href, wait_until="domcontentloaded", timeout=8000)
                if response is None or response.status in {401, 403, 429}:
                    status("source_access_restricted")
                    break
                if not response.ok or page.url != href:
                    status("http_or_redirect")
                    continue
                page.wait_for_function("() => /Mac\\.Bid ID:/i.test(document.body.innerText) && /Lot Number:/i.test(document.body.innerText)", timeout=4000)
                data, reason = parse_detail(row, page.url, page.locator("body").inner_text(timeout=2000), int(time.time()))
                status(reason)
                row["detail_collection_status"] = reason
                if data:
                    row["public_detail_evidence"] = data
                    counts["description_observed"] += 1
            except Exception:
                status("detail_unavailable")
                break
    finally:
        page.close()
    return counts

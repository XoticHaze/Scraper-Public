# Scraper agent entrypoint — canonical route first

This is an operational locator, not new execution or account authority. Apply current CommandCenter and owning-repository policy. Do not rediscover established routes or introduce another scraper just because a connector surface fails.

## Bootstrap (each new/resumed operational task)

- A user-requested clocked Manual Worker pass must obey the owner's literal first-tool clock bootstrap before any repo reads. Ordinary questions and hunts are unclocked.
- Read the current owning-repository instructions. For execution, transport or data-availability decisions also read CommandCenter `AGENTS.md`, `research/execution_route_mode_current.v1.json`, and applicable current route/registry records. Use `docs/operations/CC_GITHUB_EXECUTION_FIRST_CURRENT.md` as the recovery locator. Private Scraper authority is separate; private Actions compute is not selectable.
- For an ordinary public MAC.BID hunt, use the existing public workflow and its actual result artifact. No generic execution proof, local scraper, new scheduler, owner browser or direct Pages fetch is required.

## Canonical agent inventory retrieval

1. In `XoticHaze/Scraper-Public`, inspect actual recent successful main-branch runs of `.github/workflows/macbid-deal-engine.yml` and their engine job. Select the newest usable scan by inventory source epoch, not merely run creation time.
2. List that run's artifacts with the GitHub connector's workflow-run artifact operation (or the existing authenticated GitHub artifact route). Select the exact non-expired `macbid-deal-engine` artifact. Use the dedicated artifact download operation (`download_workflow_artifact` in the current GitHub connector); it returns a ZIP attachment/reference, not the JSON itself.
3. Consume the actual `macbid-deal-engine.json` report inside the ZIP via an admitted artifact consumer. The full UI bundle `macbid-hunt-ui` and its `catalog.json` are an alternative for final product-group and UI projections. A ZIP download alone is not proof of reading or filtering inventory. Verify archive member, schema, source epoch, degradation/coverage, record count, and selected exact lot records before reporting them. Preserve the artifact as source, any agent copy as transport/cache only.
4. Use the existing full inventory, hunt IDs, model/UPC evidence, compatibility gates, verified market fields and lot fee/tax policy. Filter expired lots against current time, sort individual lots by exact `expected_closing_utc`, retain exact lot URLs, show source observation time and distinguish verified ceilings from provisional estimates. A current snapshot is not a live bid guarantee.
5. Compact logs, phone receipts and per-hunt previews are bounded supplemental readbacks, not the full inventory. GitHub Pages is the human review surface, not a prerequisite for agent artifact retrieval.
6. If stale, use the documented existing refresh mechanism in `docs/MACBID_REFRESH_CONTINUITY.md` and observe its exact run. Do not generate irrelevant code changes to force a refresh or repeat an owner-only command without authorization. If an available current artifact can answer the request, do that before waiting for a new scan.

## Blocker and handoff contract

Before proposing replacement infrastructure or asking the owner to reconnect/install/run commands, discover the connector capabilities available in this invocation, inspect the current owning source and prior proven receipts, and attempt the applicable authorized route. Distinguish tool capability absent, artifact download failure, archive-consumption failure, stale inventory, source access restriction and missing source fields. One failed surface does not imply the canonical route is unavailable.

For operational changes or a meaningful blocker, leave a concise receipt: repository, workflow/run/job, head SHA, artifact ID/name, inventory source epoch, actual consumer result, exact failure if any, and next unfinished action. Do not claim data parsed, route restored, or deployment verified from a commit or download alone.

Historical retrieval precedent: run 46335035620, engine job 141574461120, artifact 15340070675 (`macbid-deal-engine`), successfully downloaded via the dedicated GitHub connector on 2026-11-29. This is mechanism evidence, not current inventory. Always select a fresh applicable run.

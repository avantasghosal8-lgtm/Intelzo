"""Usage reconciliation vs the vendor's own invoice (Phase 5, document/Phases/
phase-5-usage-billing-and-costs.md §4/§6 task 10): "compare our aggregates
vs Sarvam dashboard/invoice; alert if drift > 5%" — catches metering bugs
before they quietly become margin bugs.

Manual this phase (§8 rollout: "month 1-2; then scheduled") — Sarvam has no
programmatic usage-export API to pull from automatically, so the vendor-side
numbers are whatever the invoice/dashboard actually says, passed in by hand.

Run: uv run python scripts/reconcile_usage.py --month 2026-07 \
    --vendor-stt-hours 48.2 --vendor-tts-chars 1320000
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime

sys.path.insert(0, ".")

from sqlalchemy import func, select

from app.db import owner_session
from app.models import UsageMetricsMonthly
from app.rollup import rollup_usage_for_month

_DRIFT_ALERT_THRESHOLD_PCT = 5.0


def _drift_pct(ours: float, vendor: float) -> float | None:
    if vendor == 0:
        return None if ours == 0 else 100.0
    return abs(ours - vendor) / vendor * 100


async def reconcile(month: str, vendor_stt_hours: float | None, vendor_tts_chars: float | None) -> None:
    # Freshen the rollup first — comparing against a stale usage_metrics_monthly
    # would misreport a metering bug that's actually just a rollup that
    # hasn't run yet since the vendor invoice was generated.
    await rollup_usage_for_month(month)

    async with owner_session() as db:
        row = (
            await db.execute(
                select(
                    func.coalesce(func.sum(UsageMetricsMonthly.stt_seconds), 0).label("stt_seconds"),
                    func.coalesce(func.sum(UsageMetricsMonthly.tts_characters), 0).label("tts_characters"),
                    func.coalesce(func.sum(UsageMetricsMonthly.call_minutes), 0).label("call_minutes"),
                    func.count().label("tenant_count"),
                ).where(UsageMetricsMonthly.month == month)
            )
        ).one()

    our_stt_hours = float(row.stt_seconds) / 3600
    our_tts_chars = float(row.tts_characters)

    print(f"Reconciliation for {month} — {row.tenant_count} tenant(s), {float(row.call_minutes):.1f} call minutes")
    print(f"  STT: ours={our_stt_hours:.2f}h", end="")
    alarms: list[str] = []
    if vendor_stt_hours is not None:
        drift = _drift_pct(our_stt_hours, vendor_stt_hours)
        print(f"  vendor={vendor_stt_hours:.2f}h  drift={drift:.1f}%" if drift is not None else "  vendor=0h  drift=n/a")
        if drift is not None and drift > _DRIFT_ALERT_THRESHOLD_PCT:
            alarms.append(f"STT drift {drift:.1f}% exceeds {_DRIFT_ALERT_THRESHOLD_PCT}% threshold")
    else:
        print("  (no --vendor-stt-hours given, skipped)")

    print(f"  TTS: ours={our_tts_chars:.0f} chars", end="")
    if vendor_tts_chars is not None:
        drift = _drift_pct(our_tts_chars, vendor_tts_chars)
        print(f"  vendor={vendor_tts_chars:.0f} chars  drift={drift:.1f}%" if drift is not None else "  vendor=0 chars  drift=n/a")
        if drift is not None and drift > _DRIFT_ALERT_THRESHOLD_PCT:
            alarms.append(f"TTS drift {drift:.1f}% exceeds {_DRIFT_ALERT_THRESHOLD_PCT}% threshold")
    else:
        print("  (no --vendor-tts-chars given, skipped)")

    if alarms:
        print("\nALARM:")
        for alarm in alarms:
            print(f"  - {alarm}")
        sys.exit(1)
    elif vendor_stt_hours is not None or vendor_tts_chars is not None:
        print("\nNo drift alarms.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", default=datetime.now(UTC).strftime("%Y-%m"), help="YYYY-MM, defaults to current month")
    parser.add_argument("--vendor-stt-hours", type=float, default=None, help="STT hours from Sarvam's invoice/dashboard")
    parser.add_argument("--vendor-tts-chars", type=float, default=None, help="TTS characters from Sarvam's invoice/dashboard")
    args = parser.parse_args()
    asyncio.run(reconcile(args.month, args.vendor_stt_hours, args.vendor_tts_chars))


if __name__ == "__main__":
    main()

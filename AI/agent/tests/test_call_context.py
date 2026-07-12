"""Offline tests for CallContext.from_room — the per-call routing seam.

The load-bearing case: `from_room` runs *before* ctx.connect(), when the
rtc.Room has no metadata yet — routing must come from the dispatched job's
room model (server-side state), or every real call silently falls back to
the demo tenant (found live 2026-07-12: PSTN callers got the demo clinic's
Hindi greeting instead of their dialed number's flow).
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agent import ENDPOINT_ID, TENANT_ID, CallContext  # noqa: E402


def _ctx(job_metadata: str = "", rtc_metadata: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        job=SimpleNamespace(room=SimpleNamespace(metadata=job_metadata)),
        room=SimpleNamespace(metadata=rtc_metadata),
    )


def test_reads_job_room_metadata_before_connect():
    meta = json.dumps(
        {
            "entry_point": "912269980271",
            "caller_id": "+919994908197",
            "callee_id": "912269980271",
            "direction": "inbound",
        }
    )
    # rtc room metadata empty — exactly the pre-connect state.
    cc = CallContext.from_room(_ctx(job_metadata=meta, rtc_metadata=""))
    assert cc.entry_point == "912269980271"
    assert cc.caller_id == "+919994908197"
    assert cc.direction == "inbound"


def test_falls_back_to_rtc_room_metadata():
    meta = json.dumps({"entry_point": "912269980271"})
    cc = CallContext.from_room(_ctx(job_metadata="", rtc_metadata=meta))
    assert cc.entry_point == "912269980271"


def test_no_metadata_falls_back_to_demo():
    cc = CallContext.from_room(_ctx())
    assert cc.entry_point == ENDPOINT_ID
    assert cc.tenant_id == TENANT_ID


def test_malformed_metadata_falls_back_to_demo():
    cc = CallContext.from_room(_ctx(job_metadata="{not json"))
    assert cc.entry_point == ENDPOINT_ID

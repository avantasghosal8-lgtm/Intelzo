"""Post-call LLM analysis (Phase 3.5, document/Phases/phase-3.5-call-intelligence.md):
summary, sentiment, and — when the call's flow declared one — a goal-achieved
judgement against that flow's `success_criteria`. Runs inline from the same
call-completion hook as Phase 3.4's automations (no worker infra this
session either — see that phase's status note for the same call), fails
silently (never blocks the call-completion request) rather than raising.

Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6) adds a
second, independent LLM task alongside this: if the call's flow (a
prompt-type flow — workflow-type flows already capture in-call, Phase 7)
names a Form as its `extraction_form_id`, that form's fields double as a
structured-extraction schema, closing Phase 7's explicitly-deferred
"post-call LLM extraction backfill". Same gating (`sarvam_api_key`, min
call duration) and the same fail-silent posture — a bad/missing extraction
never blocks or fails the call-completion request, it just means no
`call_captures` row this time.
"""

from __future__ import annotations

import json
import uuid

from intelzo_flow_engine import collect_field_hint, validate_typed_value
from intelzo_schemas import FlowVariable
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Call, CallAnalysis, CallCapture, CallFlow, Form, TelephonyEndpoint, Transcript
from .sarvam_llm import SarvamLLM
from .settings import settings

_PROMPT_VERSION = 1
_MIN_DURATION_SECONDS = 10
_MODEL = "sarvam-30b"


async def _complete_with_repair(system: str, transcript_text: str) -> dict | None:
    """One repair retry (matching the flow-engine's own JSON-contract
    pattern), and — unlike this module's pre-Phase-8 code — an explicit
    guard around the LLM call itself: a network/API failure degrades to
    "no result" exactly like a bad JSON reply does, rather than
    propagating up and turning a transient Sarvam outage into a 500 on the
    call-completion request (the one thing this module's own docstring has
    always promised, tightened up while adding the extraction task
    alongside it)."""
    for _attempt in range(2):
        try:
            raw = await SarvamLLM(model=_MODEL).complete(
                system=system, messages=[{"role": "user", "content": transcript_text}]
            )
        except Exception:  # noqa: BLE001 - any LLM/network failure -> no result, never blocks call-completion
            continue
        data = _try_parse_json(raw)
        if data is not None:
            return data
    return None


async def analyze_call(db: AsyncSession, call: Call) -> CallAnalysis | None:
    if not settings.sarvam_api_key:
        return None
    if call.duration_seconds is not None and call.duration_seconds < _MIN_DURATION_SECONDS:
        return None

    transcripts = (
        await db.execute(select(Transcript).where(Transcript.call_id == call.id).order_by(Transcript.seq))
    ).scalars().all()
    if not transcripts:
        return None

    transcript_text = "\n".join(f"{t.speaker}: {t.text}" for t in transcripts)

    # Side effect only (writes its own call_captures row if applicable) —
    # deliberately does not change this function's return type/contract.
    await _extract_form_data(db, call, transcript_text)

    success_criteria = await _get_success_criteria(db, call)
    system = _build_system_prompt(success_criteria)

    data = await _complete_with_repair(system, transcript_text)
    if data is None:
        return None  # failure isolation: no analysis row, nothing else affected

    fields = {
        "summary": str(data.get("summary", ""))[:2000],
        "sentiment": data.get("sentiment") if data.get("sentiment") in {"positive", "neutral", "negative"} else "neutral",
        "goal_achieved": data.get("goal_achieved") if isinstance(data.get("goal_achieved"), bool) else None,
        "goal_reason": (str(data["goal_reason"])[:1000] if data.get("goal_reason") else None),
        "tags": [str(t) for t in data["tags"]][:10] if isinstance(data.get("tags"), list) else [],
    }

    existing = (
        await db.execute(select(CallAnalysis).where(CallAnalysis.call_id == call.id))
    ).scalar_one_or_none()
    if existing:
        for k, v in fields.items():
            setattr(existing, k, v)
        existing.model = _MODEL
        existing.prompt_version = _PROMPT_VERSION
        await db.flush()
        return existing

    analysis = CallAnalysis(
        tenant_id=call.tenant_id, call_id=call.id, model=_MODEL, prompt_version=_PROMPT_VERSION, **fields
    )
    db.add(analysis)
    await db.flush()
    return analysis


def _build_system_prompt(success_criteria: str | None) -> str:
    goal_fields = ""
    goal_instruction = ""
    if success_criteria:
        goal_fields = ', "goal_achieved": true|false, "goal_reason": "<short reason citing the transcript>"'
        goal_instruction = f"\n\nJudge goal_achieved against this success criteria: {success_criteria}"
    return (
        "You analyze a call transcript between a voice AI agent and a caller. "
        "Reply with strict JSON only, no markdown fences: "
        '{"summary": "<1-2 sentence summary>", '
        '"sentiment": "positive"|"neutral"|"negative"'
        f'{goal_fields}, "tags": ["<short tag>", ...]}}'
        f"{goal_instruction}"
    )


def _try_parse_json(raw: str) -> dict | None:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


async def _get_call_flow(db: AsyncSession, call: Call) -> CallFlow | None:
    endpoint = await db.get(TelephonyEndpoint, call.endpoint_id)
    if endpoint is None:
        return None
    return await db.get(CallFlow, endpoint.call_flow_id)


async def _get_success_criteria(db: AsyncSession, call: Call) -> str | None:
    flow = await _get_call_flow(db, call)
    if flow is None or flow.flow_json.get("type") != "workflow":
        return None
    return flow.flow_json.get("settings", {}).get("success_criteria") or None


async def _extract_form_data(db: AsyncSession, call: Call, transcript_text: str) -> None:
    """Phase 8 §6: a prompt-type flow's attached Form doubles as a
    post-call structured-extraction schema. Runs as its own LLM task (a
    dynamic per-tenant field list, not the fixed summary/sentiment schema
    `analyze_call` itself uses) and writes a `call_captures` row
    (`source="post_call"`) through the identical idempotent upsert
    `_ingest_call_capture` (Phase 7, `app/routers/internal.py`) uses for
    the in-call path — a retried call-completion report doesn't double-
    insert or 409 here either."""
    flow = await _get_call_flow(db, call)
    if flow is None or flow.extraction_form_id is None:
        return
    form = await db.get(Form, flow.extraction_form_id)
    if form is None:
        return

    var_defs = [FlowVariable.model_validate(f) for f in form.fields]
    if not var_defs:
        return

    field_hints = ", ".join(collect_field_hint(v.name, v) for v in var_defs)
    system = (
        "Extract the following details from this call transcript between a voice AI "
        "receptionist and a caller, only if the caller actually provided them. Reply with "
        f"strict JSON only, no markdown fences: {{{field_hints}}}"
    )
    data = await _complete_with_repair(system, transcript_text)
    if data is None:
        return

    validated = {v.name: value for v in var_defs if (value := validate_typed_value(v, data.get(v.name))) is not None}
    if not validated:
        return

    stmt = (
        pg_insert(CallCapture)
        .values(
            id=uuid.uuid4(), tenant_id=call.tenant_id, call_id=call.id, call_flow_id=flow.id,
            data=validated, form_id=form.id, source="post_call",
        )
        .on_conflict_do_update(
            index_elements=[CallCapture.call_id],
            set_={"data": validated, "call_flow_id": flow.id, "form_id": form.id, "source": "post_call"},
        )
    )
    await db.execute(stmt)

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from .. import auth as auth_lib
from ..schemas import VoiceCatalogEntry
from ..voice_catalog import get_voices

router = APIRouter(prefix="/voices", tags=["voices"])


@router.get("", response_model=list[VoiceCatalogEntry])
async def list_voices(
    provider: str | None = Query(None),
    _user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
) -> list[VoiceCatalogEntry]:
    return get_voices(provider)

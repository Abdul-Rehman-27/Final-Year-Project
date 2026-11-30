"""Calls made by tools/phone_bridge.py, the helper that runs on the reception PC next to adb. It is not a browser and has no login:
it proves itself with the shared PHONE_BRIDGE_TOKEN (backend/.env). Without a token the whole router answers 404."""
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.phone_scanner import hub


def bridge_auth(x_bridge_token: str = Header("")):
    expected = settings.PHONE_BRIDGE_TOKEN
    if not expected:
        raise HTTPException(status_code=404, detail="NOT_FOUND")
    if not secrets.compare_digest(x_bridge_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="BAD_BRIDGE_TOKEN")


router = APIRouter(prefix="/phone-bridge", tags=["phone bridge"], dependencies=[Depends(bridge_auth)])


class Device(BaseModel):
    serial: str = ""
    state: str = ""          # device | unauthorized | offline | no_permissions
    model: str = ""


class SyncBody(BaseModel):
    adb: bool = False
    devices: list[Device] = Field(default_factory=list, max_length=10)


class LaunchedBody(BaseModel):
    id: str = Field(max_length=40)


@router.post("/sync")
def sync(body: SyncBody):
    return {"sessions": hub.bridge_sync(body.adb, [d.model_dump() for d in body.devices])}


@router.post("/launched")
def launched(body: LaunchedBody):
    hub.bridge_launched(body.id)
    return {"ok": True}

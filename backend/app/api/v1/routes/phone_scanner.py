"""Public side of the phone scanner (/api/v1/phone-scanner). No login: the long random secret in the pairing link is the
credential, and it only lets the phone send QR text to one receptionist's screen. It cannot check anyone in by itself."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.phone_scanner import MAX_CODE_LEN, hub

router = APIRouter(prefix="/phone-scanner", tags=["phone scanner"])


class CodeBody(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_CODE_LEN)


def gone():
    raise HTTPException(status_code=404, detail="SESSION_EXPIRED")


@router.get("/{secret}")
def status(secret: str):
    return hub.phone_status(secret) or gone()


@router.post("/{secret}/codes")
def send_code(secret: str, body: CodeBody):
    return hub.push(secret, body.code) or gone()

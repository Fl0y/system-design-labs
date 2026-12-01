"""Autentificare: token Bearer emis de serviciul de identitate (identitate externă).

Serverul nu are un tabel local User. Proprietarul datelor private este
`sub` din tokenul verificat; nu este acceptat din corpul sau parametrii cererii.
"""

from __future__ import annotations

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .errors import ApiError

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="bearerAuth",
    description="Token de acces emis de serviciul de identitate. Claim-ul `sub` identifică Utilizatorul.",
)


DEV_TOKEN = "dev-token"  # NUMAI pentru demonstrația locală a contractului


def verify_access_token(token: str) -> str:
    """NEIMPLEMENTAT: verificarea reală a semnăturii, expirării și audienței.

    Stub de dezvoltare: acceptă doar `dev-token`, ca validarea și erorile
    declarate să poată fi încercate local. Orice alt token -> 401.
    """
    if token == DEV_TOKEN:
        return "dev-user"
    raise ApiError(401, "invalid_token", "The access token is invalid or expired")


def current_subject(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise ApiError(401, "authentication_required", "Sign in to use the Dashboard")
    return verify_access_token(credentials.credentials)

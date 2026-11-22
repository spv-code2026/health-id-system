from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.security.jwt_auth import authenticate, create_token

router = APIRouter(prefix="/api/v1/ui", tags=["ui-auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
async def ui_login(req: LoginRequest):
    user = authenticate(req.username, req.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    token = create_token(user["actor_id"], user["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "actor_id": user["actor_id"],
        "role": user["role"],
    }

"""OAuth2/JWT token endpoint для API (единый с UI auth)."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.security.auth import create_access_token
from app.security.jwt_auth import authenticate

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    access_token = create_access_token(
        data={"sub": user["actor_id"], "role": user["role"]}
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "actor_id": user["actor_id"],
        "role": user["role"],
    }

from src.auth.limits import throttle
import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from src.auth.dependencies import COOKIE, get_current_user, session_ids
from src.db.postgresql import SessionLocal
from src.models.user import AuthSession
from src.schemas.auth import AuthResponse, MessageResponse, UserLogin, UserRegister, UserResponse
from src.services.auth import authenticate_user, register_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


def secure_cookie(request):
    return not (os.getenv("COOKIE_SECURE", "true").lower() == "false"
                and request.url.scheme == "http"
                and request.url.hostname in ("localhost", "127.0.0.1", "::1"))


def finish(request, response, result, status):
    if not result.success:
        raise HTTPException(status, result.error)
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("x-session-mode") == "cookie":
        response.set_cookie(COOKIE, result.token.access_token, max_age=result.token.expires_in,
                            path="/", httponly=True, secure=secure_cookie(request), samesite="strict")
        result.token = None
    return result


@router.post("/register", dependencies=[Depends(throttle)], response_model=AuthResponse, status_code=201)
def register(user_data: UserRegister, request: Request, response: Response):
    return finish(request, response, register_user(**user_data.model_dump()), 400)


@router.post("/login", dependencies=[Depends(throttle)], response_model=AuthResponse)
def login(credentials: UserLogin, request: Request, response: Response):
    return finish(request, response, authenticate_user(**credentials.model_dump()), 401)


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response):
    try:
        uid, sid = session_ids(request)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
    else:
        with SessionLocal() as db:
            db.query(AuthSession).filter_by(id=sid, user_id=uid).delete()
            db.commit()
    if "authorization" not in request.headers:
        response.delete_cookie(COOKIE, path="/", secure=secure_cookie(request), httponly=True, samesite="strict")
    return MessageResponse(success=True, message="Logged out successfully")


@router.get("/me", response_model=UserResponse)
def me(response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return user

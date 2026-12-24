"""/api/v2/auth - sign in, sign out, who is signed in, a new password
(schema 23; app/v2/auth.py). Passwords and tokens are never logged."""

import logging
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import auth, deps, queries
from ...ingest.ratelimit import FailWindow

log = logging.getLogger("api.auth")

router = APIRouter(prefix="/auth", tags=["v2 auth"])

_QA = queries.load("auth")
_QW = queries.load("writes")

# wrong passwords per client address: 10 in 5 minutes block it for 15
_fails = FailWindow(limit=10, window_s=300, block_s=900)


def _client(request):
    return request.client.host if request.client else "?"


def _check_blocked(request):
    wait = _fails.blocked(_client(request), time.monotonic())
    if wait:
        raise HTTPException(status_code=429, detail="too many wrong passwords - try again in %d min" % (wait // 60 + 1),
                            headers={"Retry-After": str(int(wait) + 1)})


def _failed(request, what):
    _fails.failed(_client(request), time.monotonic())
    log.warning("%s refused from %s", what, _client(request))


def _me(session):
    return {k: session[k] for k in ("username", "auto", "default_password")}


@router.get("/me")
def me(session=Depends(deps.get_session)):
    """Who is signed in; 401 = the login form. auto: the read-only automatic sign-in."""
    return deps.written(_me(session))


@router.post("/login")
def login(request: Request, body: dict = Body(...)):
    """{username, password} -> the session cookie (HttpOnly) and who signed in."""
    _check_blocked(request)
    given = auth.credentials(body)
    user = None
    if given:
        with deps.connection() as conn:
            user = next(iter(deps.run(conn, _QA, "user", username=given[0])), None)
        # outside the connection: the hash takes a moment of the CPU, the pool is small
        if not auth.verify_password(given[1], user["password_hash"] if user else None):
            user = None
    if user is None:
        _failed(request, "sign-in")
        raise HTTPException(status_code=401, detail="wrong user name or password")
    token = auth.new_token()
    with deps.connection() as conn:
        deps.run(conn, _QW, "session_open", token_hash=auth.token_hash(token), user_id=user["user_id"],
                 days=auth.SESSION_DAYS)
    response = deps.written(_me(dict(user, auto=False)))
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, path="/api", httponly=True,
                        samesite="strict", secure=request.url.scheme == "https")
    return response


@router.post("/logout", status_code=204)
def logout(request: Request):
    """Ends this session, on the server too; 204 also without one."""
    token = request.cookies.get(auth.COOKIE)
    if token:
        with deps.connection() as conn:
            deps.run(conn, _QW, "session_close", token_hash=auth.token_hash(token))
    response = deps.written(None, 204)
    response.delete_cookie(auth.COOKIE, path="/api", httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return response


@router.put("/password", status_code=204)
def password(request: Request, body: dict = Body(...), session=Depends(deps.require_write)):
    """{current, new}: a new password; every other session of the user ends."""
    _check_blocked(request)
    problem = auth.password_problem(body.get("new"))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    given = auth.credentials({"username": session["username"], "password": body.get("current")})
    with deps.connection() as conn:
        user = deps.run(conn, _QA, "user", username=session["username"])[0]
    if given is None or not auth.verify_password(given[1], user["password_hash"]):
        _failed(request, "password change")
        raise HTTPException(status_code=422, detail="the current password is wrong")
    with deps.connection() as conn:
        deps.run(conn, _QW, "password_update", user_id=session["user_id"],
                 password_hash=auth.hash_password(body["new"]),
                 keep=auth.token_hash(request.cookies[auth.COOKIE]))
    return deps.written(None, 204)

"""Verified IAP identity and request-scoped permissions; no account database or credentials.

Local mode is for fictional development. Hosted identity comes only from Google's
signed assertion, never plain identity headers or caller-supplied role parameters.
"""

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str | None
    role: Literal["administrator", "viewer"]


_identity: ContextVar[Identity | None] = ContextVar("benchmark_identity", default=None)


def current_identity():
    return _identity.get()


def audit_actor():
    identity = current_identity()
    return identity.subject if identity and identity.email is not None else "local-admin"


def can_manage(enabled: bool = True) -> bool:
    identity = current_identity()
    return enabled and (identity is None or identity.role == "administrator")


def administrator_path(path: str) -> bool:
    parts = path.rstrip("/").split("/")
    return "admin" in parts or path.rstrip("/") in {
        "/api/setup/preview",
        "/api/setup/install",
        "/api/setup/example.zip",
    }


# This POST renders a report; it does not import or change portfolio data.
READ_ONLY_POSTS = {"/api/nwea/reports/board.pdf"}


class IdentityUnavailable(Exception):
    """Trusted public signing keys could not be obtained; deny access safely."""


class IAPVerifier:
    def __init__(self, audience):
        import jwt

        self.audience = audience
        self.keys = jwt.PyJWKClient(
            "https://www.gstatic.com/iap/verify/public_key-jwk",
            timeout=5,
            cache_jwk_set=True,
            lifespan=300,
        )

    def verify(self, token):
        import jwt

        try:
            if jwt.get_unverified_header(token).get("alg") != "ES256":
                raise ValueError("Invalid assertion")
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=["ES256"],
                audience=self.audience,
                issuer="https://cloud.google.com/iap",
                leeway=30,
                options={"require": ["exp", "iat", "aud", "iss", "sub", "email"]},
            )
            # IAP assertions have a maximum ten-minute lifetime plus clock skew.
            if (
                not isinstance(claims["aud"], str)
                or not isinstance(claims["sub"], str)
                or not claims["sub"]
                or not isinstance(claims["email"], str)
                or "@" not in claims["email"]
                or isinstance(claims["iat"], bool)
                or isinstance(claims["exp"], bool)
                or not isinstance(claims["iat"], (int, float))
                or not isinstance(claims["exp"], (int, float))
                or not 0 < claims["exp"] - claims["iat"] <= 660
            ):
                raise ValueError("Invalid assertion")
            return claims
        except jwt.PyJWKClientConnectionError:
            raise IdentityUnavailable from None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            raise ValueError("Invalid assertion") from None


class AccessMiddleware:
    def __init__(self, app, *, settings, management_enabled):
        self.app = app
        self.mode = settings.benchmark_access_mode
        self.origin = settings.benchmark_public_origin
        self.management_enabled = management_enabled
        self.admins = frozenset(
            s.strip() for s in settings.benchmark_admin_subjects.split(",") if s.strip()
        )
        self.verifier = IAPVerifier(settings.benchmark_iap_audience) if self.mode == "iap" else None

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        method = scope["method"]
        headers = Headers(scope=scope)

        async def protected_send(message):
            if message["type"] == "http.response.start":
                response = MutableHeaders(scope=message)
                response["Cache-Control"] = "private, no-store"
                response["X-Content-Type-Options"] = "nosniff"
                response["X-Frame-Options"] = "DENY"
                response["Referrer-Policy"] = "same-origin"
            await send(message)

        async def reject(status, detail):
            await JSONResponse({"detail": detail}, status_code=status)(
                scope, receive, protected_send
            )

        # Public health response has no data, identity, configuration or storage details.
        if path == "/health" and method in {"GET", "HEAD"}:
            return await self.app(scope, receive, protected_send)
        # A restored child application inherits the already verified outer request.
        if current_identity() is not None:
            return await self.app(scope, receive, protected_send)
        if self.verifier:
            assertions = headers.getlist("x-goog-iap-jwt-assertion")
            if len(assertions) != 1 or not assertions[0] or len(assertions[0]) > 16384:
                return await reject(401, "Sign in through the approved Benchmark website.")
            try:
                claims = await run_in_threadpool(self.verifier.verify, assertions[0])
            except IdentityUnavailable:
                return await reject(
                    503, "Sign-in verification is temporarily unavailable. Try again shortly."
                )
            except ValueError:
                return await reject(
                    401,
                    "Your sign-in could not be verified. Open Benchmark through its approved website.",
                )
            role = (
                "administrator"
                if self.management_enabled and claims["sub"] in self.admins
                else "viewer"
            )
            identity = Identity(claims["sub"], claims["email"], role)
        else:
            identity = Identity(
                "fictional-local-user",
                None,
                "administrator" if self.management_enabled else "viewer",
            )

        read_only_post = method == "POST" and path.rstrip("/") in READ_ONLY_POSTS
        changes_data = method not in {"GET", "HEAD", "OPTIONS"} and not read_only_post
        if identity.role != "administrator" and (changes_data or administrator_path(path)):
            return await reject(
                403, "Administrator access is required. You can view results and download reports."
            )
        # Cookies authenticate hosted browser requests. Require an exact origin for every POST,
        # including report rendering; never trust forwarded host/scheme headers for this check.
        if self.verifier and method not in {"GET", "HEAD", "OPTIONS"}:
            if (
                headers.getlist("origin") != [self.origin]
                or headers.get("sec-fetch-site") == "cross-site"
            ):
                return await reject(403, "Submit requests from the approved Benchmark website.")
        token = _identity.set(identity)
        try:
            await self.app(scope, receive, protected_send)
        finally:
            _identity.reset(token)

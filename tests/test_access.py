"""Offline IAP signatures and permissions. Keys/accounts/data are generated fictionally."""

import time
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api.core.access import IAPVerifier, IdentityUnavailable, current_identity
from apps.api.core.config import Settings, get_settings
from apps.api.main import create_app
from packages.development.synthetic import configuration_scope, create_synthetic_workspace
from packages.setup.example import build_example

ORIGIN = "https://benchmark.example.invalid"
AUDIENCE = "/projects/123456789/global/backendServices/987654321"


@pytest.fixture
def signed(monkeypatch):
    private = ec.generate_private_key(ec.SECP256R1())
    public = jwt.algorithms.ECAlgorithm.to_jwk(private.public_key(), as_dict=True)
    public.update(kid="fictional-test-key", alg="ES256", use="sig")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [public]})

    def token(subject="fictional-viewer", **changes):
        now = int(time.time())
        claims = {
            "sub": subject,
            "email": "fictional@example.invalid",
            "iat": now,
            "exp": now + 300,
            "aud": AUDIENCE,
            "iss": "https://cloud.google.com/iap",
        }
        claims.update(changes)
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, private, algorithm="ES256", headers={"kid": public["kid"]})

    return token


@pytest.fixture
def hosted(monkeypatch, tmp_path, signed):
    for key, value in {
        "APP_ENV": "production",
        "BENCHMARK_ACCESS_MODE": "iap",
        "BENCHMARK_IAP_AUDIENCE": AUDIENCE,
        "BENCHMARK_PUBLIC_ORIGIN": ORIGIN,
        "BENCHMARK_ADMIN_SUBJECTS": "fictional-admin",
        "LOCAL_ADMIN_ENABLED": "true",
        "SETUP_ALLOW_OPERATIONAL": "false",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    static = tmp_path / "out"
    static.mkdir()
    (static / "index.html").write_text("<h1>Fictional dashboard</h1>")
    with TestClient(
        create_app(
            dashboard_database_path=tmp_path / "absent.sqlite", dashboard_static_path=static
        ),
        base_url=ORIGIN,
    ) as client:
        yield client


def headers(token, **extra):
    return {"x-goog-iap-jwt-assertion": token, "origin": ORIGIN, **extra}


def test_production_cannot_start_with_local_access():
    with pytest.raises(ValidationError, match="Production requires"):
        Settings(app_env="production", benchmark_access_mode="local")
    with pytest.raises(ValidationError):
        Settings(app_env="misspelled-production")


@pytest.mark.parametrize(
    "values",
    [
        {"benchmark_iap_audience": ""},
        {"benchmark_public_origin": "http://benchmark.example.invalid"},
        {"benchmark_public_origin": ORIGIN + "/path"},
        {"benchmark_public_origin": "https://user:password@benchmark.example.invalid"},
    ],
)
def test_hosted_mode_requires_explicit_audience_and_https_origin(values):
    settings = {
        "benchmark_access_mode": "iap",
        "benchmark_iap_audience": AUDIENCE,
        "benchmark_public_origin": ORIGIN,
    }
    with pytest.raises(ValidationError):
        Settings(**(settings | values))


def test_health_is_public_but_pages_apis_and_docs_require_verified_identity(hosted):
    assert hosted.get("/health").json() == {"status": "ok"}
    for path in [
        "/",
        "/api/access/me",
        "/api/setup/status",
        "/api/dashboard/context",
        "/docs",
        "/openapi.json",
    ]:
        response = hosted.get(path)
        assert response.status_code == 401
        assert "no-store" in response.headers["cache-control"]
    assert not current_identity()


def test_plain_headers_and_duplicate_assertions_do_not_authenticate(hosted, signed):
    assert (
        hosted.get(
            "/api/access/me",
            headers={
                "x-goog-authenticated-user-email": "admin@example.invalid",
                "x-benchmark-role": "administrator",
            },
        ).status_code
        == 401
    )
    assert (
        hosted.get(
            "/api/access/me",
            headers=[
                ("x-goog-iap-jwt-assertion", signed()),
                ("x-goog-iap-jwt-assertion", signed()),
            ],
        ).status_code
        == 401
    )


def test_verified_subject_controls_role_and_browser_identity_is_not_cached(hosted, signed):
    for subject, role in [
        ("fictional-admin", "administrator"),
        ("fictional-viewer", "viewer"),
        ("fictional-admin", "administrator"),
    ]:
        response = hosted.get("/api/access/me", headers=headers(signed(subject)))
        assert response.status_code == 200
        assert response.json()["role"] == role
        assert response.json()["subject"] == subject
        assert response.headers["cache-control"] == "private, no-store"
    # An email or role claim cannot promote an unlisted immutable subject.
    response = hosted.get(
        "/api/access/me",
        headers=headers(signed(email="admin@example.invalid", role="administrator")),
    )
    assert response.json()["role"] == "viewer"
    assert hosted.get("/api/access/me").status_code == 401


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1},
        {"iat": 4102444800},
        {"aud": "/projects/another/backend"},
        {"iss": "https://untrusted.example.invalid"},
        {"sub": ""},
        {"email": ""},
        {"exp": int(time.time()) + 3600},
        {"aud": [AUDIENCE]},
    ],
)
def test_invalid_claims_are_rejected_without_echoing_the_assertion(hosted, signed, changes):
    assertion = signed(**changes)
    response = hosted.get("/api/access/me", headers=headers(assertion))
    assert response.status_code == 401
    assert assertion not in response.text


def test_missing_claim_wrong_signature_and_disallowed_algorithm_are_rejected(signed):
    verifier = IAPVerifier(AUDIENCE)
    for claim in ["sub", "email", "exp", "iat", "aud", "iss"]:
        # None tells the fixture helper to omit a required claim entirely.
        with pytest.raises(ValueError):
            verifier.verify(signed(**{claim: None}))
    claims = jwt.decode(signed(), options={"verify_signature": False})
    forged = jwt.encode(
        claims,
        ec.generate_private_key(ec.SECP256R1()),
        algorithm="ES256",
        headers={"kid": "fictional-test-key"},
    )
    with pytest.raises(ValueError):
        verifier.verify(forged)
    for algorithm, key in [
        ("none", ""),
        ("HS256", "fictional-test-secret-which-is-not-an-operational-credential"),
    ]:
        with pytest.raises(ValueError):
            verifier.verify(jwt.encode(claims, key, algorithm=algorithm))


def test_key_outage_fails_closed_and_does_not_expose_transport_details(hosted, signed, monkeypatch):
    def unavailable(self):
        raise jwt.PyJWKClientConnectionError("FICTIONAL_PRIVATE_ERROR_MARKER")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", unavailable)
    response = hosted.get("/api/access/me", headers=headers(signed()))
    assert response.status_code == 503
    assert "FICTIONAL_PRIVATE_ERROR_MARKER" not in response.text
    with pytest.raises(IdentityUnavailable):
        IAPVerifier(AUDIENCE).verify(signed())


def test_viewer_denied_every_registered_mutation_except_read_only_report(hosted, signed):
    from apps.api.core.access import READ_ONLY_POSTS

    for route in hosted.app.routes:
        for method in getattr(route, "methods", set()) - {"GET", "HEAD", "OPTIONS"}:
            if method == "POST" and route.path in READ_ONLY_POSTS:
                continue
            # Refusal precedes body parsing, UUID validation and database access.
            response = hosted.request(
                method, route.path, content=b"fictional-unread-body", headers=headers(signed())
            )
            assert response.status_code == 403, (method, route.path, response.status_code)
    for path in [
        "/api/admin/goals",
        "/api/admin/goals/draft/preview?kind=micip",
        "/api/nwea/admin/data",
        "/api/school-index/admin/history",
        "/api/assessment-trends/admin/imports/fictional/source",
        "/api/setup/example.zip",
    ]:
        assert hosted.get(path, headers=headers(signed())).status_code == 403
    assert (
        hosted.post("/api/future-unregistered-write", headers=headers(signed())).status_code == 403
    )


@pytest.mark.parametrize("origin", [None, "https://untrusted.example.invalid", "null"])
def test_administrator_post_requires_exact_public_origin(hosted, signed, origin):
    h = {"x-goog-iap-jwt-assertion": signed("fictional-admin")}
    if origin is not None:
        h["origin"] = origin
    assert hosted.post("/api/setup/preview", content=b"not-read", headers=h).status_code == 403


def test_administrator_reaches_validation_but_viewer_does_not(hosted, signed):
    assert (
        hosted.post(
            "/api/setup/preview", content=b"fictional", headers=headers(signed("fictional-admin"))
        ).status_code
        == 415
    )
    assert (
        hosted.post(
            "/api/setup/preview", content=b"fictional", headers=headers(signed())
        ).status_code
        == 403
    )


def test_concurrent_identities_do_not_share_permissions(hosted, signed):
    def role(subject):
        return hosted.get("/api/access/me", headers=headers(signed(subject))).json()["role"]

    subjects = ["fictional-admin", "fictional-viewer"] * 8
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(role, subjects)) == ["administrator", "viewer"] * 8


def test_local_viewer_preserves_results_and_reports_without_management(tmp_path):
    home = create_synthetic_workspace(tmp_path / "fictional")
    db = home / "data/data/benchmark.sqlite"
    with configuration_scope(home / "config", home / "data", home / "state", home / "cache"):
        with TestClient(create_app(dashboard_database_path=db)) as admin:
            paths = [
                "/api/dashboard/overview",
                "/api/dashboard/goals?kind=authorizer",
                "/api/dashboard/goals?kind=micip",
                "/api/nwea/overview",
            ]
            expected = {path: admin.get(path).json() for path in paths}
            assert admin.get("/api/access/me").json()["role"] == "administrator"
        with TestClient(
            create_app(dashboard_database_path=db, local_admin_enabled=False)
        ) as viewer:
            for path in paths:
                response = viewer.get(path)
                assert response.status_code == 200
                assert response.json() == expected[path]
            for path in [
                "/api/nwea/context",
                "/api/nwea-results/context",
                "/api/school-index/context",
                "/api/assessment-trends/context",
                "/api/mi-school-data/context",
            ]:
                assert viewer.get(path).json()["can_manage"] is False
            assert viewer.get("/api/setup/status").json()["can_setup"] is False
            assert viewer.get("/api/admin/goals").status_code == 403
            assert viewer.post("/api/nwea/reports/board.pdf", json={}).status_code == 422
            report = viewer.get("/api/review/coverage/report")
            assert report.status_code == 200


def test_hosted_setup_preserves_identity_after_workspace_selection(hosted, signed, tmp_path):
    package = build_example(tmp_path / "fictional-package").read_bytes()
    h = headers(signed("fictional-admin"), **{"content-type": "application/zip"})
    preview = hosted.post("/api/setup/preview", content=package, headers=h)
    assert preview.status_code == 200
    h.update(
        {
            "x-benchmark-preview": preview.json()["confirmation_token"],
            "x-benchmark-aggregate-confirmed": "yes",
        }
    )
    assert hosted.post("/api/setup/install", content=package, headers=h).status_code == 200
    for subject, manage in [("fictional-admin", True), ("fictional-viewer", False)]:
        h = headers(signed(subject))
        assert hosted.get("/api/nwea/context", headers=h).json()["can_manage"] is manage
        assert hosted.get("/api/access/me", headers=h).json()["subject"] == subject
        assert hosted.get("/api/dashboard/goals?kind=authorizer", headers=h).status_code == 200
    h = headers(signed("fictional-admin"))
    draft = hosted.post("/api/admin/goals/draft", headers=h)
    assert draft.status_code == 200
    assert draft.json()["draft"]["actor"] == "fictional-admin"
    assert draft.json()["local_only"] is False
    published = hosted.post("/api/admin/goals/publish", headers=h)
    assert published.status_code == 200
    assert published.json()["published"]["actor"] == "fictional-admin"
    assert hosted.get("/api/dashboard/context").status_code == 401


def test_headless_child_app_also_requires_authentication(monkeypatch, tmp_path, signed):
    for key, value in {
        "BENCHMARK_ACCESS_MODE": "iap",
        "BENCHMARK_IAP_AUDIENCE": AUDIENCE,
        "BENCHMARK_PUBLIC_ORIGIN": ORIGIN,
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    with TestClient(
        create_app(dashboard_database_path=tmp_path / "absent.sqlite", enable_setup=False)
    ) as client:
        assert client.get("/api/access/me").status_code == 401
        assert client.get("/api/access/me", headers=headers(signed())).json()["role"] == "viewer"

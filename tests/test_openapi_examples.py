"""Send every documented OpenAPI example to the API and verify response parity."""

import re

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from credsbanking.api import create_app  # noqa: E402
from credsbanking.api_examples import SAMPLE_STATEMENT_CSV  # noqa: E402

REF_RE = re.compile(r"^CB-\d{4}-\d{5}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")


def _extract_request_example(spec: dict, op: dict):
    rb = op.get("requestBody")
    if not rb:
        return None
    app_json = rb.get("content", {}).get("application/json")
    if not app_json:
        return None
    if "examples" in app_json:
        first = next(iter(app_json["examples"].values()))
        return first["value"]
    if "example" in app_json:
        return app_json["example"]
    ref = app_json.get("schema", {}).get("$ref", "")
    if ref.startswith("#/components/schemas/"):
        schema_name = ref.split("/")[-1]
        return spec["components"]["schemas"][schema_name].get("example")
    return None


def _extract_response_example(op: dict):
    for status, resp in op.get("responses", {}).items():
        if str(status).startswith("2"):
            content = resp.get("content", {}).get("application/json", {})
            if "example" in content:
                return int(status), content["example"]
            if "examples" in content:
                first = next(iter(content["examples"].values()))
                return int(status), first["value"]
    return None, None


def _normalize(obj, ref_value: str = ""):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if v is None:
                continue
            if k in ("created_at", "updated_at", "at") and isinstance(v, str):
                assert TS_RE.match(v), f"Unexpected timestamp format for {k}: {v}"
                out[k] = "2027-01-02T12:00:00"
            elif k in ("hash", "ref_prev_hash") and isinstance(v, str):
                out[k] = "<hash>"
            else:
                out[k] = _normalize(v, ref_value)
        return out
    if isinstance(obj, list):
        return [_normalize(x, ref_value) for x in obj]
    if isinstance(obj, str) and ref_value:
        return obj.replace(ref_value, "CB-2701-00001")
    return obj


def test_every_endpoint_has_openapi_examples():
    spec = create_app().openapi()
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            status, resp_ex = _extract_response_example(op)
            assert resp_ex is not None, f"{method.upper()} {path} is missing a 2xx response example"
            if "requestBody" in op and "application/json" in op["requestBody"].get("content", {}):
                req_ex = _extract_request_example(spec, op)
                assert req_ex is not None, f"{method.upper()} {path} is missing a JSON request example"


def test_openapi_examples_match_live_api(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "openapi.db"))
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKEN", "test-officer-token")
    client = TestClient(create_app())
    spec = client.get("/openapi.json").json()
    headers = {"Authorization": "Bearer test-officer-token"}

    # 1. Stateless endpoints
    for path, method in (
        ("/health", "get"),
        ("/v1/statuses", "get"),
        ("/v1/schemes", "get"),
        ("/v1/eligibility", "post"),
        ("/v1/analyze", "post"),
    ):
        op = spec["paths"][path][method]
        expected_status, expected_body = _extract_response_example(op)
        req_body = _extract_request_example(spec, op)
        resp = client.request(method, path, json=req_body)
        assert resp.status_code == expected_status, f"{method.upper()} {path} returned {resp.status_code}"
        assert _normalize(resp.json()) == expected_body, f"Response drift on {method.upper()} {path}"

    # 2. Multipart statement upload endpoint
    parse_op = spec["paths"]["/v1/statements/parse"]["post"]
    parse_status, parse_expected = _extract_response_example(parse_op)
    parse_resp = client.post(
        "/v1/statements/parse",
        files={"file": ("sunita_statement.csv", SAMPLE_STATEMENT_CSV.encode(), "text/csv")},
    )
    assert parse_resp.status_code == parse_status
    assert _normalize(parse_resp.json()) == parse_expected

    # 3. Stateful application lifecycle endpoints
    submit_op = spec["paths"]["/v1/applications"]["post"]
    submit_status, submit_expected = _extract_response_example(submit_op)
    submit_req = _extract_request_example(spec, submit_op)
    submit_resp = client.post("/v1/applications", json=submit_req)
    assert submit_resp.status_code == submit_status
    submit_body = submit_resp.json()
    ref = submit_body["ref"]
    assert REF_RE.match(ref)
    assert _normalize(submit_body, ref) == submit_expected

    for path_tmpl, method, use_auth, req_needed in (
        ("/v1/applications/{ref}", "get", False, False),
        ("/v1/officer/applications", "get", True, False),
        ("/v1/officer/applications/{ref}", "get", True, False),
        ("/v1/officer/applications/{ref}", "patch", True, True),
    ):
        op = spec["paths"][path_tmpl][method]
        expected_status, expected_body = _extract_response_example(op)
        url = path_tmpl.format(ref=ref)
        req_json = _extract_request_example(spec, op) if req_needed else None
        resp = client.request(method, url, json=req_json, headers=headers if use_auth else None)
        assert resp.status_code == expected_status, f"{method.upper()} {url} returned {resp.status_code}"
        assert _normalize(resp.json(), ref) == _normalize(expected_body), (
            f"Response drift on {method.upper()} {path_tmpl}"
        )

"""Asking for a record that isn't there answers 404 and says what was missing."""

import pytest

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("path, detail", [
    ("/api/patients/nope/profile", "patient not found"),
    ("/api/app/patients/nope/home", "patient not found"),
    ("/api/app/caregivers/nope/home", "caregiver not found"),
    ("/api/app/doctors/nope/overview", "doctor not found"),
    ("/api/app/calls/nope", "call not found"),
])
async def test_missing_records_are_404(client, mongo, path, detail):  # client: signed in as staff
    res = await client.get(path)
    assert (res.status_code, res.json()["detail"]) == (404, detail)


@pytest.mark.parametrize("method, path, detail", [
    ("PATCH", "/api/patients/nope", "patient not found"),
    ("POST", "/api/caregivers/nope/alerts/seen", "caregiver not found"),
    ("POST", "/api/caregivers/nope/alerts/x/seen", "caregiver not found"),
])
async def test_writes_to_missing_records_are_404(client, mongo, method, path, detail):
    res = await client.request(method, path, json={})
    assert (res.status_code, res.json()["detail"]) == (404, detail)

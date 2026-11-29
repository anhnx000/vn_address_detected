"""Kiểm thử HTTP trong tiến trình (không cần service đang lên, không cần GPU)."""

import pytest
from fastapi.testclient import TestClient

from vnaddress.web.api import app

TEXT = "Trụ sở: phường Điện Biên, quận Ba Đình, Hà Nội."


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_extract(client):
    r = client.post("/v1/extract", json={"chunks_original": [TEXT]})
    [loc] = r.json()["locations"]
    assert TEXT[loc["start_position"]:loc["end_position"]] == loc["value"]


def test_convert(client):
    r = client.post("/v1/convert",
                    json={"addresses": ["phường Bến Nghé, Quận 1, TP.HCM"]})
    [item] = r.json()["items"]
    assert item["status"] == "converted"
    assert item["new"]["ward"] == "Phường Sài Gòn"


def test_extract_and_convert(client):
    r = client.post("/v1/extract_and_convert", json={"chunks_original": [TEXT]})
    [item] = r.json()["items"]
    assert item["new"]["ward"] == "Phường Ba Đình"


@pytest.mark.parametrize("path, body", [
    ("/v1/extract", {"chunks_original": []}),
    ("/v1/convert", {}),
    ("/v1/extract_and_convert", {"chunks_original": []}),
])
def test_empty_input_is_rejected(client, path, body):
    assert client.post(path, json=body).status_code == 422


def test_too_many_chunks(client):
    r = client.post("/v1/extract", json={"chunks_original": ["x"] * 5001})
    assert r.status_code in (413, 422)

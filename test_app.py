import os

os.environ["DB_PATH"] = ":memory:"

from fastapi.testclient import TestClient

import app


def test_extract_emails_prefers_site_domain():
    html = "a@gmail.com info@shop.in logo@2x.png info@shop.in"
    assert app.extract_emails(html, "https://www.shop.in/about") == ["info@shop.in", "a@gmail.com"]


def test_render_fills_placeholders():
    out = app.render("Hi $company, $website $missing", {"name": "Acme", "website": "acme.com"})
    assert out == "Hi Acme, acme.com $missing"


def test_unsubscribe_token_checks():
    client = TestClient(app.app)
    assert client.get("/unsubscribe", params={"id": 1, "token": "bad"}).status_code == 400
    assert client.get("/unsubscribe", params={"id": 1, "token": app.unsubscribe_token(1)}).status_code == 200


def test_import_csv(tmp_path):
    app.DB_PATH = str(tmp_path / "t.db")
    client = TestClient(app.app)
    csv = "Name,Email,Website\nA,a@x.com,x.com\nB,,y.com\n"
    assert client.post("/import", json={"csv": csv, "category": "pharmacy"}).json() == {"added": 2}
    rows = client.get("/contacts").json()
    assert {r["name"] for r in rows} == {"A", "B"}
    assert all(r["category"] == "pharmacy" for r in rows)

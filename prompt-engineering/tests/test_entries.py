def test_create_returns_draft(client):
    response = client.post(
        "/entries",
        json={
            "version": "1.4.0",
            "title": "Dark mode",
            "body": "Finally.",
        },
    )
    assert response.status_code == 201
    assert response.json()["published_at"] is None


def test_drafts_are_not_listed(client, draft):
    assert client.get("/entries").json() == []
    assert client.get(f"/entries/{draft['id']}").status_code == 404


def test_publish_makes_entry_public(client, draft):
    response = client.post(f"/entries/{draft['id']}/publish")
    assert response.status_code == 200
    listed = client.get("/entries").json()
    assert [entry["id"] for entry in listed] == [draft["id"]]


def test_publish_twice_conflicts(client, draft):
    client.post(f"/entries/{draft['id']}/publish")
    response = client.post(f"/entries/{draft['id']}/publish")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_update_entry(client, draft):
    response = client.patch(
        f"/entries/{draft['id']}",
        json={"title": "Dark mode everywhere"},
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Dark mode everywhere"
    assert response.json()["body"] == "Finally."


def test_delete_entry(client, draft):
    assert client.delete(f"/entries/{draft['id']}").status_code == 204
    assert (
        client.patch(
            f"/entries/{draft['id']}", json={"title": "x"}
        ).status_code
        == 404
    )


def test_unknown_entry_uses_error_format(client):
    response = client.get("/entries/999")
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Entry 999 not found",
        }
    }


def test_validation_uses_error_format(client):
    response = client.post(
        "/entries", json={"version": "", "title": "x", "body": "y"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"

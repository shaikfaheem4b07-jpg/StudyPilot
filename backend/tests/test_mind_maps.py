"""Mind maps: extractive generation, saved edits, validation and ownership."""
from __future__ import annotations

from tests.conftest import SAMPLE_PAGES, make_pdf, new_client, register_user, upload_pdf


def _ready(client, filename="os-notes.pdf") -> dict:
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename=filename)
    assert response.status_code == 202, response.text
    document = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert document["status"] == "ready"
    return document


def _create(client, document_id) -> dict:
    response = client.post("/api/v1/mind-maps", json={"document_id": document_id})
    assert response.status_code == 201, response.text
    return response.json()


def test_mind_map_is_built_from_document_words_and_sentences(client):
    register_user(client)
    document = _ready(client)

    mind_map = _create(client, document["id"])

    assert mind_map["title"] == "Mind map: os-notes"
    assert mind_map["document_id"] == document["id"]
    graph = mind_map["graph"]
    assert len(graph["nodes"]) >= 3
    assert graph["nodes"][0]["id"] == "root"
    assert graph["nodes"][0]["label"] == "os-notes"
    node_ids = {node["id"] for node in graph["nodes"]}
    for edge in graph["edges"]:
        assert edge["source"] in node_ids and edge["target"] in node_ids
        assert edge["source"] != edge["target"]
    leaves = [node for node in graph["nodes"] if node["id"] not in {"root"} and node["id"].startswith("b") and "l" in node["id"]]
    assert leaves
    for leaf in leaves:
        assert "page " in (leaf["detail"] or "")
        assert len(leaf["label"]) <= 160


def test_mind_map_edit_is_saved(client):
    register_user(client)
    document = _ready(client)
    mind_map = _create(client, document["id"])
    graph = mind_map["graph"]
    graph["nodes"].append({"id": "mine", "label": "My own note", "detail": None})
    graph["edges"].append({"id": "e-mine", "source": "root", "target": "mine", "label": None})

    response = client.put(
        f"/api/v1/mind-maps/{mind_map['id']}",
        json={"title": "My map", "graph": graph},
    )
    assert response.status_code == 200, response.text
    saved = client.get(f"/api/v1/mind-maps/{mind_map['id']}").json()
    assert saved["title"] == "My map"
    assert any(node["id"] == "mine" for node in saved["graph"]["nodes"])
    listed = client.get("/api/v1/mind-maps").json()
    assert listed["total"] == 1


def test_invalid_graph_is_rejected(client):
    register_user(client)
    document = _ready(client)
    mind_map = _create(client, document["id"])

    bad_edge = {
        "nodes": [{"id": "a", "label": "A"}],
        "edges": [{"id": "e1", "source": "a", "target": "missing"}],
    }
    response = client.put(f"/api/v1/mind-maps/{mind_map['id']}", json={"graph": bad_edge})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_graph"

    self_loop = {
        "nodes": [{"id": "a", "label": "A"}],
        "edges": [{"id": "e1", "source": "a", "target": "a"}],
    }
    response = client.put(f"/api/v1/mind-maps/{mind_map['id']}", json={"graph": self_loop})
    assert response.status_code == 422

    empty_label = {"nodes": [{"id": "a", "label": "   "}], "edges": []}
    response = client.put(f"/api/v1/mind-maps/{mind_map['id']}", json={"graph": empty_label})
    assert response.status_code == 422

    too_many = {"nodes": [{"id": f"n{i}", "label": "x"} for i in range(61)], "edges": []}
    response = client.put(f"/api/v1/mind-maps/{mind_map['id']}", json={"graph": too_many})
    assert response.status_code == 422


def test_mind_map_needs_a_ready_owned_document(client, app):
    register_user(client)
    other = new_client(app)
    register_user(other, email="other-map@example.com")
    document = _ready(other, filename="other.pdf")

    response = client.post("/api/v1/mind-maps", json={"document_id": document["id"]})
    assert response.status_code == 404

    response = client.get("/api/v1/mind-maps/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_other_user_cannot_edit_or_delete(client, app, db_session):
    owner = register_user(client)
    document = _ready(client)
    mind_map = _create(client, document["id"])

    other = new_client(app)
    register_user(other, email="intruder-map@example.com")
    graph = {"nodes": [{"id": "x", "label": "X"}], "edges": []}
    assert other.put(f"/api/v1/mind-maps/{mind_map['id']}", json={"graph": graph}).status_code == 404
    assert other.delete(f"/api/v1/mind-maps/{mind_map['id']}").status_code == 404
    assert other.get(f"/api/v1/mind-maps/{mind_map['id']}").status_code == 404
    assert owner.id  # owner still has it
    assert client.delete(f"/api/v1/mind-maps/{mind_map['id']}").status_code == 204
    assert client.get("/api/v1/mind-maps").json()["total"] == 0

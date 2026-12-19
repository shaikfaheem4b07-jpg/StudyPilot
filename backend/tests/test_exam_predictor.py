"""Exam predictor: evidence, confidence labels and honest limits."""
from __future__ import annotations

from tests.conftest import make_pdf, new_client, register_user, upload_pdf

PAPER_ONE = [
    "Operating systems past paper 2023. "
    "Explain how round robin scheduling uses a time quantum. "
    "Describe how virtual memory uses a page table for paging. "
    "Why does the scheduler need a ready queue?",
    "Compare the least recently used page replacement policy with first in first out. "
    "Explain how an inode stores file metadata.",
]
PAPER_TWO = [
    "Operating systems past paper 2024. "
    "A process scheduler chooses the next process. "
    "Explain the page table and paging for virtual memory. "
    "Describe the job of a file system inode.",
]
PAPER_THREE = [
    "Operating systems past paper 2025. "
    "Explain virtual memory and the page table. "
    "Describe a device driver and an interrupt handler. "
    "Explain the page table again with an example.",
]


def _ready(client, pages, filename) -> dict:
    response = upload_pdf(client, make_pdf(pages), filename=filename)
    assert response.status_code == 202, response.text
    document = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert document["status"] == "ready"
    return document


def _predict(client, document_ids, **payload):
    response = client.post(
        "/api/v1/exams/predictions", json={"document_ids": document_ids, **payload}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_prediction_lists_topics_with_page_evidence(client):
    register_user(client)
    first = _ready(client, PAPER_ONE, "paper-2023.pdf")
    second = _ready(client, PAPER_TWO, "paper-2024.pdf")
    third = _ready(client, PAPER_THREE, "paper-2025.pdf")

    result = _predict(client, [first["id"], second["id"], third["id"]], limit=10)

    assert result["paper_count"] == 3
    assert [paper["filename"] for paper in result["papers"]] == [
        "paper-2023.pdf",
        "paper-2024.pdf",
        "paper-2025.pdf",
    ]
    topics = {item["topic"].lower(): item for item in result["items"]}
    memory_topic = topics.get("memory")
    assert memory_topic is not None
    assert memory_topic["paper_count"] == 3
    assert memory_topic["confidence"] == "high"
    assert "3 of 3" in memory_topic["basis"]
    assert memory_topic["evidence"]
    for evidence in memory_topic["evidence"]:
        assert evidence["filename"] in {"paper-2023.pdf", "paper-2024.pdf", "paper-2025.pdf"}
        assert evidence["page"] >= 1
        assert evidence["snippet"]
    assert "not a guarantee" in result["disclaimer"]
    assert result["flags"] == []


def test_one_paper_is_low_confidence_and_flagged(client):
    register_user(client)
    only = _ready(client, PAPER_TWO, "paper-2024.pdf")

    result = _predict(client, [only["id"]])

    assert result["paper_count"] == 1
    assert result["flags"] == ["few_papers"]
    assert result["items"]
    assert {item["confidence"] for item in result["items"]} == {"low"}


def test_prediction_is_repeatable(client):
    register_user(client)
    first = _ready(client, PAPER_ONE, "paper-2023.pdf")
    second = _ready(client, PAPER_TWO, "paper-2024.pdf")

    one = _predict(client, [first["id"], second["id"]])
    two = _predict(client, [first["id"], second["id"]])

    assert one == two


def test_prediction_needs_papers_and_owned_documents(client, app):
    register_user(client)
    response = client.post("/api/v1/exams/predictions", json={"document_ids": []})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "no_past_papers"

    other = new_client(app)
    register_user(other, email="other-student@example.com")
    document = _ready(other, PAPER_TWO, "other-paper.pdf")

    response = client.post("/api/v1/exams/predictions", json={"document_ids": [document["id"]]})
    assert response.status_code == 404


def test_rejects_bad_limit(client):
    register_user(client)
    response = client.post(
        "/api/v1/exams/predictions",
        json={"document_ids": ["00000000-0000-0000-0000-000000000000"], "limit": 99},
    )
    assert response.status_code == 422

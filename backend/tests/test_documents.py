"""Document upload validation, ingestion, jobs, rename/delete/reprocess."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select

from app.models import (
    VECTOR_MODELS,
    Document,
    DocumentChunk,
    DocumentPage,
    EmbeddingSpace,
    ProcessingJob,
)
from app.rag.worker import run_once
from tests.conftest import (
    SAMPLE_PAGES,
    encrypt_pdf,
    make_pdf,
    new_client,
    register_user,
    upload_pdf,
)


def _upload_sample(client, filename="os-notes.pdf", **data):
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename=filename, **data)
    assert response.status_code == 202, response.text
    return response.json()


def test_upload_processes_pdf_into_pages_chunks_and_vectors(client, db_session):
    user = register_user(client)
    queued = _upload_sample(client, filename="../dir/../../os-notes.pdf")
    assert queued["status"] == "queued"
    assert queued["filename"] == "os-notes.pdf"

    detail = client.get(f"/api/v1/documents/{queued['id']}")
    assert detail.status_code == 200
    doc = detail.json()
    assert doc["status"] == "ready"
    assert doc["failure_code"] is None
    assert doc["page_count"] == 3
    assert [p["page_number"] for p in doc["pages"]] == [1, 2, 3]
    assert all(p["char_count"] > 0 for p in doc["pages"])
    assert doc["chunk_count"] > 0
    assert doc["job"]["status"] == "done"
    assert doc["job"]["attempts"] == 1
    assert doc["embedding_space_id"] is not None

    pages = list(
        db_session.execute(
            select(DocumentPage)
            .where(DocumentPage.document_id == doc["id"])
            .order_by(DocumentPage.page_number)
        ).scalars()
    )
    assert len(pages) == 3
    assert "Round robin scheduling" in pages[0].text
    assert "least recently used" in pages[1].text

    chunks = list(
        db_session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc["id"])
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
    )
    assert len(chunks) == doc["chunk_count"]
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert all(c.owner_id != user.id or str(c.owner_id) == user.id for c in chunks)
    assert all(1 <= c.page_number <= 3 for c in chunks)

    vectors = sum(
        db_session.execute(select(func.count()).select_from(model)).scalar_one()
        for model in VECTOR_MODELS.values()
    )
    assert vectors == len(chunks)
    assert doc["embedding_model"] == "local-lexical-hash-v1"
    assert doc["embedding_dim"] == 384

    space = db_session.execute(select(EmbeddingSpace)).scalar_one()
    assert space.provider == "local_lexical"
    assert space.model == "local-lexical-hash-v1"
    assert space.dim == 384
    assert space.semantic is False
    assert str(doc["embedding_space_id"]) == str(space.id)

    stored = db_session.execute(select(Document).where(Document.id == doc["id"])).scalar_one()
    file_path = Path(client.app.state.settings.upload_dir) / stored.stored_name
    assert file_path.is_file()
    assert stored.stored_name.endswith(".pdf")
    assert "/" not in stored.stored_name and ".." not in stored.stored_name


def test_chunks_never_cross_page_boundaries(client, db_session):
    register_user(client)

    def long_page(topic: str) -> str:
        return "\n".join(
            f"{topic} rule {i}: value {i} belongs to topic {topic} and explains detail {i}."
            for i in range(40)
        )

    pdf_bytes = make_pdf([long_page("Alpha"), long_page("Beta")])
    response = upload_pdf(client, pdf_bytes, filename="long.pdf")
    assert response.status_code == 202
    doc_id = response.json()["id"]

    chunks = list(
        db_session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc_id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
    )
    pages = {
        p.page_number: p.text
        for p in db_session.execute(
            select(DocumentPage).where(DocumentPage.document_id == doc_id)
        ).scalars()
    }
    page_one_chunks = [c for c in chunks if c.page_number == 1]
    page_two_chunks = [c for c in chunks if c.page_number == 2]
    assert len(page_one_chunks) > 1
    assert len(page_two_chunks) > 1
    assert len(chunks) == len(page_one_chunks) + len(page_two_chunks)
    for chunk in chunks:
        flat_chunk = " ".join(chunk.text.split())
        flat_page = " ".join(pages[chunk.page_number].split())
        assert flat_chunk in flat_page
        other_page = 2 if chunk.page_number == 1 else 1
        assert flat_chunk not in " ".join(pages[other_page].split())


def test_upload_rejects_non_pdf_empty_and_oversized_files(app_factory):
    app = app_factory(MAX_UPLOAD_BYTES=400)
    client = new_client(app)
    register_user(client)

    not_pdf = upload_pdf(client, b"hello, this is plain text", filename="notes.pdf")
    assert not_pdf.status_code == 415
    assert not_pdf.json()["error"]["code"] == "unsupported_file_type"

    empty = upload_pdf(client, b"", filename="empty.pdf")
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "empty_file"

    big = make_pdf(SAMPLE_PAGES)
    assert len(big) > 400
    oversized = upload_pdf(client, big, filename="big.pdf")
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "file_too_large"

    assert client.get("/api/v1/documents").json()["total"] == 0
    upload_dir = Path(app.state.settings.upload_dir)
    assert list(upload_dir.iterdir()) == []


def test_corrupt_pdf_fails_honestly(client, db_session):
    register_user(client)
    response = upload_pdf(client, b"%PDF-1.4\nthis is not a real pdf body\n", filename="broken.pdf")
    assert response.status_code == 202
    doc = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["failure_code"] == "corrupt_pdf"
    assert doc["failure_message"] == "The file is not a readable PDF. It may be damaged."
    assert doc["job"]["status"] == "failed"
    assert doc["job"]["error_code"] == "corrupt_pdf"
    assert doc["chunk_count"] == 0
    assert doc["pages"] == []

    summary = client.post(f"/api/v1/documents/{doc['id']}/summary")
    assert summary.status_code == 409
    assert summary.json()["error"]["code"] == "document_not_ready"
    assert db_session.execute(select(func.count()).select_from(DocumentChunk)).scalar_one() == 0


def test_encrypted_pdf_fails_honestly(client):
    register_user(client)
    protected = encrypt_pdf(make_pdf(SAMPLE_PAGES), "secret")
    response = upload_pdf(client, protected, filename="locked.pdf")
    assert response.status_code == 202
    doc = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["failure_code"] == "encrypted_pdf"
    assert "password-protected" in doc["failure_message"]
    assert doc["chunk_count"] == 0


def test_scanned_pdf_fails_honestly(client):
    register_user(client)
    response = upload_pdf(client, make_pdf([None, None]), filename="scan.pdf")
    assert response.status_code == 202
    doc = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["failure_code"] == "scanned_or_empty"
    assert "scanned PDF" in doc["failure_message"]
    assert "OCR is not available yet" in doc["failure_message"]
    assert doc["chunk_count"] == 0
    assert doc["page_count"] is None


def test_rename_document(client):
    register_user(client)
    doc = _upload_sample(client)
    renamed = client.patch(f"/api/v1/documents/{doc['id']}", json={"filename": "  new/../../name.pdf  "})
    assert renamed.status_code == 200
    assert renamed.json()["filename"] == "name.pdf"
    assert client.get(f"/api/v1/documents/{doc['id']}").json()["filename"] == "name.pdf"
    assert client.patch(f"/api/v1/documents/{doc['id']}", json={"filename": "   "}).status_code == 422
    assert client.patch(f"/api/v1/documents/{doc['id']}", json={"filename": "x" * 300}).status_code == 422


def test_delete_document_removes_rows_file_and_links(client, db_session):
    register_user(client)
    doc = _upload_sample(client)
    conversation = client.post(
        "/api/v1/conversations", json={"title": "With doc", "document_ids": [doc["id"]]}
    ).json()
    assert conversation["document_ids"] == [doc["id"]]

    stored = db_session.execute(select(Document).where(Document.id == doc["id"])).scalar_one()
    stored_name = stored.stored_name
    file_path = Path(client.app.state.settings.upload_dir) / stored_name

    deleted = client.delete(f"/api/v1/documents/{doc['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/documents/{doc['id']}").status_code == 404
    assert not file_path.exists()

    for model in (Document, DocumentPage, DocumentChunk, *VECTOR_MODELS.values(), ProcessingJob):
        assert db_session.execute(select(func.count()).select_from(model)).scalar_one() == 0
    conversation_after = client.get(f"/api/v1/conversations/{conversation['id']}")
    assert conversation_after.status_code == 200
    assert conversation_after.json()["document_ids"] == []


def test_reprocess_rebuilds_derived_rows(client, db_session):
    register_user(client)
    doc = _upload_sample(client)
    first_chunks = list(
        db_session.execute(
            select(DocumentChunk.id).where(DocumentChunk.document_id == doc["id"])
        ).scalars()
    )
    assert len(first_chunks) > 0

    reprocessed = client.post(f"/api/v1/documents/{doc['id']}/reprocess")
    assert reprocessed.status_code == 202
    assert reprocessed.json()["status"] == "queued"

    detail = client.get(f"/api/v1/documents/{doc['id']}").json()
    assert detail["status"] == "ready"
    assert detail["job"]["status"] == "done"
    assert detail["job"]["attempts"] == 1
    assert detail["chunk_count"] == len(first_chunks)

    jobs = list(
        db_session.execute(
            select(ProcessingJob).where(ProcessingJob.document_id == doc["id"]).order_by(ProcessingJob.created_at)
        ).scalars()
    )
    assert len(jobs) == 2
    assert all(job.status == "done" for job in jobs)

    second_chunks = list(
        db_session.execute(
            select(DocumentChunk.id).where(DocumentChunk.document_id == doc["id"])
        ).scalars()
    )
    assert len(second_chunks) == len(first_chunks)
    assert set(second_chunks).isdisjoint(set(first_chunks))


def test_external_job_runner_stays_queued_until_worker_runs(app_factory):
    app = app_factory(JOB_RUNNER="external")
    client = new_client(app)
    register_user(client)
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename="queued.pdf")
    assert response.status_code == 202
    doc_id = response.json()["id"]

    queued = client.get(f"/api/v1/documents/{doc_id}").json()
    assert queued["status"] == "queued"
    assert queued["job"]["status"] == "queued"
    assert queued["chunk_count"] == 0
    assert client.post(f"/api/v1/documents/{doc_id}/summary").status_code == 409
    # A second reprocess request while a job is queued is rejected.
    assert client.post(f"/api/v1/documents/{doc_id}/reprocess").status_code == 409

    assert run_once(app.state.engine, app.state.settings, "test-worker") is True
    assert run_once(app.state.engine, app.state.settings, "test-worker") is False

    detail = client.get(f"/api/v1/documents/{doc_id}").json()
    assert detail["status"] == "ready"
    assert detail["job"]["status"] == "done"
    assert detail["job"]["attempts"] == 1
    assert detail["chunk_count"] > 0


def test_upload_with_subject_and_subject_scoping(app):
    client_a = new_client(app)
    register_user(client_a, email="owner@example.com")
    subject = client_a.post("/api/v1/subjects", json={"name": "OS"}).json()
    doc = _upload_sample(client_a, subject_id=subject["id"])
    assert doc["subject_id"] == subject["id"]

    client_b = new_client(app)
    register_user(client_b, email="other@example.com")
    foreign_subject = upload_pdf(
        client_b, make_pdf(SAMPLE_PAGES), filename="b.pdf", subject_id=subject["id"]
    )
    assert foreign_subject.status_code == 404

    # Deleting a subject keeps documents and clears their subject link.
    assert client_a.delete(f"/api/v1/subjects/{subject['id']}").status_code == 204
    assert client_a.get(f"/api/v1/documents/{doc['id']}").json()["subject_id"] is None


def test_document_list_filters_and_pagination(client):
    register_user(client)
    first = _upload_sample(client, filename="one.pdf")
    second = _upload_sample(client, filename="two.pdf")
    failed = upload_pdf(client, b"%PDF-1.4\nbroken\n", filename="broken.pdf").json()

    listed = client.get("/api/v1/documents").json()
    assert listed["total"] == 3
    assert {item["id"] for item in listed["items"]} == {first["id"], second["id"], failed["id"]}

    ready = client.get("/api/v1/documents", params={"status": "ready"}).json()
    assert ready["total"] == 2
    assert all(item["status"] == "ready" for item in ready["items"])

    only_failed = client.get("/api/v1/documents", params={"status": "failed"}).json()
    assert [item["id"] for item in only_failed["items"]] == [failed["id"]]

    page = client.get("/api/v1/documents", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_document_page_text_and_missing_page(client):
    register_user(client)
    doc = _upload_sample(client)
    page_two = client.get(f"/api/v1/documents/{doc['id']}/pages/2")
    assert page_two.status_code == 200
    assert "Virtual memory" in page_two.json()["text"]
    assert page_two.json()["page_number"] == 2
    missing = client.get(f"/api/v1/documents/{doc['id']}/pages/99")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

"""Mind map generation and graph validation.

A mind map is a small JSON graph: nodes with a label, edges between nodes.
The generator is deterministic and extractive. Every branch is a repeated word
from the document, and every leaf is a verbatim sentence with its page, so the
map never claims something the document does not say.
"""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessment.generator import STOPWORDS, WORD_RE, select_ready_documents
from app.errors import AppError
from app.models import Document, DocumentPage
from app.rag.chunking import normalize_ws, split_sentences

MAX_NODES = 60
MAX_EDGES = 120
MAX_LABEL = 160
MAX_DETAIL = 400
MAX_BRANCHES = 5
MAX_LEAVES_PER_BRANCH = 2
MIN_WORD_LENGTH = 5


class GraphNode(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    label: str = Field(min_length=1, max_length=MAX_LABEL)
    detail: str | None = Field(default=None, max_length=MAX_DETAIL)

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A node label cannot be empty.")
        return value


class GraphEdge(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    source: str = Field(min_length=1, max_length=40)
    target: str = Field(min_length=1, max_length=40)
    label: str | None = Field(default=None, max_length=MAX_LABEL)


class MindMapGraph(BaseModel):
    nodes: list[GraphNode] = Field(min_length=1, max_length=MAX_NODES)
    edges: list[GraphEdge] = Field(default_factory=list, max_length=MAX_EDGES)

    @model_validator(mode="after")
    def _check_graph(self) -> "MindMapGraph":
        node_ids = [node.id for node in self.nodes]
        if len(set(node_ids)) != len(node_ids):
            raise ValueError("Node ids must be unique.")
        known = set(node_ids)
        edge_ids: set[str] = set()
        pairs: set[tuple[str, str]] = set()
        for edge in self.edges:
            if edge.id in edge_ids:
                raise ValueError("Edge ids must be unique.")
            edge_ids.add(edge.id)
            if edge.source not in known or edge.target not in known:
                raise ValueError("Every edge must connect two nodes in this map.")
            if edge.source == edge.target:
                raise ValueError("An edge cannot connect a node to itself.")
            pair = (edge.source, edge.target)
            if pair in pairs:
                raise ValueError("The same connection appears more than once.")
            pairs.add(pair)
        return self


def _key(word: str) -> str:
    lowered = word.lower()
    if len(lowered) > 4 and lowered.endswith("s") and not lowered.endswith("ss"):
        return lowered[:-1]
    return lowered


def generate_mind_map(db: Session, *, owner_id: uuid.UUID, document_id: uuid.UUID) -> dict:
    """Build a small graph from one ready document."""
    documents: list[Document] = select_ready_documents(db, owner_id, [document_id], None)
    document = documents[0]
    pages = db.execute(
        select(DocumentPage.page_number, DocumentPage.text)
        .where(DocumentPage.document_id == document.id)
        .order_by(DocumentPage.page_number)
    ).all()

    # key -> {display, mentions, leaves[(page, sentence)]}
    branches: dict[str, dict] = {}
    for page_number, text in pages:
        for sentence in split_sentences(text):
            clean = normalize_ws(sentence)
            if len(clean) < 30:
                # PDF line breaks make short fragments; they read badly as leaves.
                continue
            for word in WORD_RE.findall(clean):
                key = _key(word)
                if len(key) < MIN_WORD_LENGTH or word.lower() in STOPWORDS:
                    continue
                branch = branches.setdefault(
                    key, {"display": word.lower(), "mentions": 0, "leaves": []}
                )
                branch["mentions"] += 1
                if len(branch["leaves"]) < MAX_LEAVES_PER_BRANCH:
                    leaf = clean[:MAX_LABEL]
                    if all(item[1] != leaf for item in branch["leaves"]):
                        branch["leaves"].append((page_number, leaf))

    ranked = sorted(
        branches.values(),
        key=lambda item: (-item["mentions"], item["display"]),
    )[:MAX_BRANCHES]

    stem = document.filename[:-4] if document.filename.lower().endswith(".pdf") else document.filename
    nodes = [{"id": "root", "label": stem[:MAX_LABEL], "detail": "Root idea"}]
    edges: list[dict] = []
    for index, branch in enumerate(ranked, start=1):
        branch_id = f"b{index}"
        nodes.append(
            {
                "id": branch_id,
                "label": branch["display"].capitalize(),
                "detail": f"Word that repeats {branch['mentions']} time(s) in this document.",
            }
        )
        edges.append({"id": f"e-root-{branch_id}", "source": "root", "target": branch_id, "label": None})
        for leaf_index, (page_number, sentence) in enumerate(branch["leaves"], start=1):
            leaf_id = f"{branch_id}l{leaf_index}"
            nodes.append(
                {
                    "id": leaf_id,
                    "label": sentence,
                    "detail": f"{document.filename}, page {page_number}",
                }
            )
            edges.append(
                {"id": f"e-{branch_id}-{leaf_id}", "source": branch_id, "target": leaf_id, "label": None}
            )

    graph = MindMapGraph(nodes=nodes, edges=edges).model_dump()
    if len(graph["nodes"]) == 1:
        raise AppError(
            422,
            "not_enough_content",
            "This document does not have enough repeated words to build a mind map.",
        )
    return graph

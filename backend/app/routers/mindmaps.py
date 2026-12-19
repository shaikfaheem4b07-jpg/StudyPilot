"""Mind maps saved as validated JSON graphs."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import ValidationError
from sqlalchemy import select

from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.errors import AppError
from app.models import Document, MindMap
from app.schemas import MindMapCreateRequest, MindMapListOut, MindMapOut, MindMapUpdateRequest
from app.study.mindmaps import MindMapGraph, generate_mind_map

router = APIRouter(prefix="/mind-maps", tags=["mind-maps"])


def _graph_out(payload: dict) -> dict:
    try:
        return MindMapGraph.model_validate(payload).model_dump()
    except ValidationError as exc:
        raise AppError(409, "invalid_graph", "This mind map has invalid graph data.") from exc


def _out(mind_map: MindMap) -> MindMapOut:
    return MindMapOut(
        id=mind_map.id,
        title=mind_map.title,
        document_id=mind_map.document_id,
        graph=mind_map.graph,
        created_at=mind_map.created_at,
        updated_at=mind_map.updated_at,
    )


@router.post("", status_code=201, response_model=MindMapOut)
def create_mind_map(payload: MindMapCreateRequest, auth: CurrentAuth, db: DbSession):
    graph = generate_mind_map(db, owner_id=auth.user.id, document_id=payload.document_id)
    document = db.get(Document, payload.document_id)
    stem = document.filename[:-4] if document and document.filename.lower().endswith(".pdf") else (
        document.filename if document else "Mind map"
    )
    mind_map = MindMap(
        owner_id=auth.user.id,
        document_id=payload.document_id,
        title=(payload.title or f"Mind map: {stem}")[:200],
        graph=graph,
    )
    db.add(mind_map)
    db.flush()
    record_audit(
        db,
        "mind_map.create",
        actor_user_id=auth.user.id,
        entity_type="mind_map",
        entity_id=mind_map.id,
    )
    db.commit()
    return _out(mind_map)


@router.get("", response_model=MindMapListOut)
def list_mind_maps(auth: CurrentAuth, db: DbSession):
    maps = list(
        db.execute(
            select(MindMap)
            .where(MindMap.owner_id == auth.user.id)
            .order_by(MindMap.created_at.desc(), MindMap.id.desc())
        ).scalars()
    )
    return MindMapListOut(items=[_out(item) for item in maps], total=len(maps))


@router.get("/{mind_map_id}", response_model=MindMapOut)
def get_mind_map(mind_map_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    return _out(get_owned_or_404(db, MindMap, mind_map_id, auth.user.id))


@router.put("/{mind_map_id}", response_model=MindMapOut)
def update_mind_map(
    mind_map_id: uuid.UUID, payload: MindMapUpdateRequest, auth: CurrentAuth, db: DbSession
):
    mind_map = get_owned_or_404(db, MindMap, mind_map_id, auth.user.id)
    try:
        graph = MindMapGraph.model_validate(payload.graph)
    except ValidationError as exc:
        raise AppError(422, "invalid_graph", "The mind map graph is not valid.") from exc
    if payload.title is not None:
        mind_map.title = payload.title
    mind_map.graph = graph.model_dump()
    mind_map.updated_at = utcnow()
    record_audit(
        db,
        "mind_map.update",
        actor_user_id=auth.user.id,
        entity_type="mind_map",
        entity_id=mind_map.id,
        meta={"nodes": len(graph.nodes), "edges": len(graph.edges)},
    )
    db.commit()
    return _out(mind_map)


@router.delete("/{mind_map_id}", status_code=204)
def delete_mind_map(mind_map_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    mind_map = get_owned_or_404(db, MindMap, mind_map_id, auth.user.id)
    record_audit(
        db,
        "mind_map.delete",
        actor_user_id=auth.user.id,
        entity_type="mind_map",
        entity_id=mind_map.id,
    )
    db.delete(mind_map)
    db.commit()
    return None

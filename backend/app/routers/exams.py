"""Exam predictor API.

The client sends the past papers it wants to compare. The answer lists the
topics that repeat across those papers, with page evidence and a confidence
label. Nothing is stored and no AI provider is used.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.assessment.predictor import predict_topics
from app.deps import CurrentAuth, DbSession
from app.schemas import ExamPredictionOut, ExamPredictionRequest

router = APIRouter(prefix="/exams", tags=["exams"])


@router.post("/predictions", response_model=ExamPredictionOut)
def create_prediction(payload: ExamPredictionRequest, auth: CurrentAuth, db: DbSession):
    result = predict_topics(
        db,
        owner_id=auth.user.id,
        document_ids=payload.document_ids,
        limit=payload.limit,
    )
    return ExamPredictionOut(**result)

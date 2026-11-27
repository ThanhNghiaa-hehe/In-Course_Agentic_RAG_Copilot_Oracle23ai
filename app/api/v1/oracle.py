from fastapi import APIRouter, Query
from app.services.oracle_db import (
    fetch_courses_summary,
    fetch_student_chat_history,
    fetch_students_stats,
)

router = APIRouter(tags=["Oracle 23ai Management"])


@router.get("/courses", summary="Danh sách khóa học và thống kê chunks trong Oracle 23ai")
async def list_courses():
    return {"courses": await fetch_courses_summary()}


@router.get("/students", summary="Danh sách sinh viên và thống kê lượt hỏi đáp")
async def list_students():
    return {"students": await fetch_students_stats()}


@router.get("/chat/history", summary="Lịch sử hỏi đáp của sinh viên từ CHAT_QUERIES")
async def get_chat_history(
    student_id: str = Query(default="anonymous", description="Mã sinh viên"),
    limit: int = Query(default=20, ge=1, le=100),
):
    return await fetch_student_chat_history(student_id=student_id, limit=limit)

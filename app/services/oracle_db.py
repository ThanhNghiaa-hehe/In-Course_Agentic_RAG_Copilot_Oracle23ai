import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import oracledb

from app.config import settings

logger = logging.getLogger("uvicorn.error")

_oracle_pool: Optional[oracledb.ConnectionPool] = None
_oracle_vector_client: Optional["OracleVectorClient"] = None


def get_oracle_pool() -> oracledb.ConnectionPool:
    """
    Singleton Dependency Provider cho Oracle ConnectionPool (python-oracledb Thin mode).
    Sử dụng sync thread-safe ConnectionPool kết hợp asyncio.to_thread() để tránh lỗi
    ProactorEventLoop bytearray trên Windows Python 3.11 và tương thích mọi event loop.
    """
    global _oracle_pool
    if _oracle_pool is None:
        logger.info(
            f"[OracleService] Khởi tạo ConnectionPool kết nối tới: {settings.ORACLE_DSN}"
        )
        oracledb.defaults.fetch_lobs = False
        _oracle_pool = oracledb.create_pool(
            user=settings.ORACLE_USER,
            password=settings.ORACLE_PASSWORD,
            dsn=settings.ORACLE_DSN,
            min=settings.ORACLE_POOL_MIN,
            max=settings.ORACLE_POOL_MAX,
            increment=1,
        )
    return _oracle_pool


async def close_oracle_pool() -> None:
    """Đóng kết nối Oracle ConnectionPool gracefully khi FastAPI shutdown."""
    global _oracle_pool, _oracle_vector_client
    if _oracle_pool is not None:
        logger.info("[OracleService] Đang đóng Oracle ConnectionPool...")
        pool_to_close = _oracle_pool
        _oracle_pool = None
        _oracle_vector_client = None
        try:
            await asyncio.to_thread(pool_to_close.close, True)
        except Exception as exc:
            logger.warning(f"[OracleService] Cảnh báo khi đóng pool Oracle: {exc}")
        logger.info("[OracleService] Đã đóng kết nối Oracle 23ai an toàn.")


def _read_lob_sync(val: Any) -> Any:
    if hasattr(val, "read"):
        return val.read()
    return val


@dataclass
class OracleScoredPoint:
    """Bản ghi kết quả truy xuất tương thích cấu trúc ScoredPoint của RetrievalService."""

    id: str
    score: float
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OracleQueryResponse:
    """Container tương thích thuộc tính `.points` của RetrievalService."""

    points: List[OracleScoredPoint] = field(default_factory=list)


def _compile_filter_to_sql(
    filter_obj: Any,
    binds: Dict[str, Any],
    prefix: str = "p",
) -> str:
    """
    Chuyển đổi Qdrant Filter (must=[FieldCondition(...)]) sang mệnh đề WHERE SQL tham số hóa an toàn.
    Hỗ trợ: course_id, lesson_id, lesson_seq, content_type, start_sec, code_scope.
    """
    if filter_obj is None:
        return "1 = 1"

    allowed_columns = {
        "course_id": "course_id",
        "lesson_id": "lesson_id",
        "lesson_seq": "lesson_seq",
        "content_type": "content_type",
        "start_sec": "start_sec",
        "end_sec": "end_sec",
        "code_scope": "code_scope",
    }

    clauses: List[str] = []
    must_conds = getattr(filter_obj, "must", None) or []
    idx = 0

    for cond in must_conds:
        key = getattr(cond, "key", None)
        col = allowed_columns.get(key)
        if not col:
            continue

        match_obj = getattr(cond, "match", None)
        if match_obj is not None:
            if hasattr(match_obj, "value") and match_obj.value is not None:
                bname = f"{prefix}_{idx}"
                idx += 1
                binds[bname] = match_obj.value
                clauses.append(f"{col} = :{bname}")
            elif hasattr(match_obj, "any") and match_obj.any:
                vals = list(match_obj.any)
                in_names: List[str] = []
                for v in vals:
                    bname = f"{prefix}_{idx}"
                    idx += 1
                    binds[bname] = v
                    in_names.append(f":{bname}")
                clauses.append(f"{col} IN ({', '.join(in_names)})")

        range_obj = getattr(cond, "range", None)
        if range_obj is not None:
            for op_attr, sql_op in (
                ("gt", ">"),
                ("gte", ">="),
                ("lt", "<"),
                ("lte", "<="),
            ):
                r_val = getattr(range_obj, op_attr, None)
                if r_val is not None:
                    bname = f"{prefix}_{idx}"
                    idx += 1
                    binds[bname] = r_val
                    clauses.append(f"{col} {sql_op} :{bname}")

    return " AND ".join(clauses) if clauses else "1 = 1"


def _vector_to_str(vec: Any) -> str:
    if hasattr(vec, "tolist"):
        vec = vec.tolist()
    return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"


def _row_to_scored_point_sync(row: Tuple[Any, ...], has_distance: bool = True) -> OracleScoredPoint:
    """Ánh xạ 1 dòng từ LESSON_CHUNKS sang OracleScoredPoint (đọc LOB ngay trong worker thread)."""
    (
        chunk_id,
        lesson_id,
        course_id,
        lesson_seq,
        content_type,
        start_sec,
        end_sec,
        start_label,
        end_label,
        raw_text,
        video_title,
        code_scope,
        code_language,
        file_path,
        start_line,
        end_line,
        context_code,
        approx_video_sec,
        *rest,
    ) = row

    raw_text_val = _read_lob_sync(raw_text)
    context_code_val = _read_lob_sync(context_code)

    score = 1.0
    if has_distance and rest:
        dist = float(rest[0] if rest[0] is not None else 1.0)
        score = max(0.0, min(1.0, 1.0 - dist))

    payload: Dict[str, Any] = {
        "course_id": course_id,
        "lesson_id": lesson_id,
        "lesson_seq": int(lesson_seq) if lesson_seq is not None else 0,
        "content_type": content_type or "video_transcript",
        "start_sec": int(start_sec) if start_sec is not None else 0,
        "end_sec": int(end_sec) if end_sec is not None else 0,
        "start_label": start_label,
        "end_label": end_label,
        "raw_text": raw_text_val or "",
    }
    if video_title is not None:
        payload["video_title"] = video_title
    if code_scope is not None:
        payload["code_scope"] = code_scope
    if code_language is not None:
        payload["code_language"] = code_language
        payload["language"] = code_language
    if file_path is not None:
        payload["file_path"] = file_path
    if start_line is not None:
        payload["start_line"] = int(start_line)
    if end_line is not None:
        payload["end_line"] = int(end_line)
    if context_code_val is not None:
        payload["context_code"] = context_code_val
    if approx_video_sec is not None:
        payload["approx_video_sec"] = int(approx_video_sec)

    return OracleScoredPoint(
        id=str(chunk_id),
        score=score,
        payload=payload,
    )


class OracleVectorClient:
    """
    Adapter triển khai giao diện `.query_points(...)` và `.scroll(...)`
    trực tiếp trên Oracle Database 23ai AI Vector Search (`VECTOR_DISTANCE(..., COSINE)`).
    Giữ tương thích 100% với RetrievalService và các bộ test mock.
    """

    _SELECT_COLS = """
        chunk_id, lesson_id, course_id, lesson_seq, content_type,
        start_sec, end_sec, start_label, end_label, raw_text,
        video_title, code_scope, code_language, file_path,
        start_line, end_line, context_code, approx_video_sec
    """

    def _run_vector_branch_sync(
        self,
        dense_vec: Any,
        filter_obj: Any,
        limit: int,
    ) -> List[OracleScoredPoint]:
        pool = get_oracle_pool()
        binds: Dict[str, Any] = {
            "qvec": _vector_to_str(dense_vec),
            "top_k": int(max(1, limit)),
        }
        where_sql = _compile_filter_to_sql(filter_obj, binds, prefix="f")
        sql = f"""
            SELECT {self._SELECT_COLS},
                   VECTOR_DISTANCE(embedding, TO_VECTOR(:qvec, 1024, FLOAT32), COSINE) AS distance
            FROM LESSON_CHUNKS
            WHERE {where_sql}
              AND embedding IS NOT NULL
            ORDER BY VECTOR_DISTANCE(embedding, TO_VECTOR(:qvec, 1024, FLOAT32), COSINE) ASC
            FETCH FIRST :top_k ROWS ONLY
        """
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, binds)
                rows = cur.fetchall()
                return [_row_to_scored_point_sync(r, has_distance=True) for r in rows]

    async def _run_vector_branch(
        self,
        dense_vec: Any,
        filter_obj: Any,
        limit: int,
    ) -> List[OracleScoredPoint]:
        return await asyncio.to_thread(self._run_vector_branch_sync, dense_vec, filter_obj, limit)

    async def query_points(
        self,
        collection_name: Optional[str] = None,
        prefetch: Optional[List[Any]] = None,
        query: Any = None,
        limit: int = 10,
        **kwargs: Any,
    ) -> OracleQueryResponse:
        """
        Thực thi truy xuất Vector Cosine trên Oracle 23ai song song theo từng nhánh
        Prefetch đa phương thức (`video_transcript` và `code_ast`), sau đó dung hợp kết quả.
        """
        branches: List[Tuple[Any, Any, int]] = []
        if prefetch:
            for pf in prefetch:
                if getattr(pf, "using", "dense") == "dense" and getattr(pf, "query", None) is not None:
                    branches.append(
                        (pf.query, getattr(pf, "filter", None), int(getattr(pf, "limit", limit) or limit))
                    )
        elif query is not None and isinstance(query, (list, tuple)):
            branches.append((query, kwargs.get("query_filter"), int(limit)))

        if not branches:
            return OracleQueryResponse(points=[])

        branch_results = await asyncio.gather(
            *[self._run_vector_branch(vec, flt, br_limit) for vec, flt, br_limit in branches]
        )

        # Dung hợp Reciprocal Rank Fusion (RRF) đối xứng giữa các nhánh Prefetch (Video + Code AST)
        # đảm bảo ứng viên top đầu của mỗi phương thức đều vào tới tầng Cross-Encoder Reranker.
        rrf_k = 60.0
        rrf_scores: Dict[str, float] = {}
        best_cosine: Dict[str, float] = {}
        points_by_id: Dict[str, OracleScoredPoint] = {}

        for pts in branch_results:
            for rank, pt in enumerate(pts, start=1):
                rrf_scores[pt.id] = rrf_scores.get(pt.id, 0.0) + (1.0 / (rrf_k + rank))
                if pt.id not in best_cosine or pt.score > best_cosine[pt.id]:
                    best_cosine[pt.id] = pt.score
                    points_by_id[pt.id] = pt

        fused_points: List[OracleScoredPoint] = []
        for pid, pt in points_by_id.items():
            # Quy đổi điểm RRF về miền [0.0, 1.0] (tương thích SearchChunkResult.rrf_score <= 1.0)
            combined = min(1.0, rrf_scores[pid] * 30.0 + 0.05 * best_cosine[pid])
            fused_points.append(
                OracleScoredPoint(id=pt.id, score=round(combined, 6), payload=pt.payload)
            )

        fused_points.sort(key=lambda p: p.score, reverse=True)
        return OracleQueryResponse(points=fused_points[: int(limit)])

    def _scroll_sync(
        self,
        scroll_filter: Any = None,
        limit: int = 64,
    ) -> Tuple[List[OracleScoredPoint], Optional[Any]]:
        pool = get_oracle_pool()
        binds: Dict[str, Any] = {"lim": int(max(1, limit))}
        where_sql = _compile_filter_to_sql(scroll_filter, binds, prefix="s")
        sql = f"""
            SELECT {self._SELECT_COLS}
            FROM LESSON_CHUNKS
            WHERE {where_sql}
            ORDER BY lesson_seq ASC, start_sec ASC
            FETCH FIRST :lim ROWS ONLY
        """
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, binds)
                rows = cur.fetchall()
                points = [_row_to_scored_point_sync(r, has_distance=False) for r in rows]
                return points, None

    async def scroll(
        self,
        collection_name: Optional[str] = None,
        scroll_filter: Any = None,
        limit: int = 64,
        with_payload: bool = True,
        with_vectors: bool = False,
        **kwargs: Any,
    ) -> Tuple[List[OracleScoredPoint], Optional[Any]]:
        """
        Truy vấn quan hệ thuần túy theo filter (`course_id`, `lesson_seq`, `content_type`, `start_sec`)
        phục vụ định vị mốc thời gian video mà không cần tính embedding.
        """
        return await asyncio.to_thread(self._scroll_sync, scroll_filter, limit)


def get_oracle_vector_client() -> OracleVectorClient:
    global _oracle_vector_client
    if _oracle_vector_client is None:
        _oracle_vector_client = OracleVectorClient()
    return _oracle_vector_client


def _check_oracle_health_sync() -> Dict[str, Any]:
    pool = get_oracle_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM LESSON_CHUNKS")
            total_chunks = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT content_type, COUNT(*)
                FROM LESSON_CHUNKS
                GROUP BY content_type
                """
            )
            breakdown = {row[0]: int(row[1]) for row in cur.fetchall()}

            cur.execute(
                """
                SELECT status
                FROM user_indexes
                WHERE index_name = 'IDX_LESSON_CHUNKS_VECTOR'
                """
            )
            idx_row = cur.fetchone()
            vector_index_status = idx_row[0] if idx_row else "MISSING"

    return {
        "status": "healthy" if total_chunks > 0 and vector_index_status == "VALID" else "degraded",
        "database": "Oracle Database 23ai",
        "dsn": settings.ORACLE_DSN,
        "total_chunks": total_chunks,
        "breakdown": breakdown,
        "vector_index_status": vector_index_status,
    }


async def check_oracle_health() -> Dict[str, Any]:
    """Kiểm tra trạng thái kết nối Oracle 23ai, bảng LESSON_CHUNKS và Vector Index HNSW."""
    try:
        return await asyncio.to_thread(_check_oracle_health_sync)
    except Exception as exc:
        logger.error(f"[OracleService] Lỗi kiểm tra health Oracle 23ai: {exc}")
        return {
            "status": "unhealthy",
            "database": "Oracle Database 23ai",
            "dsn": settings.ORACLE_DSN,
            "error": str(exc),
        }


def _log_chat_interaction_sync(
    student_id: str,
    course_id: str,
    lesson_id: str,
    user_prompt: str,
    ai_response: str,
    target_video_sec: Optional[int],
) -> None:
    pool = get_oracle_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.callproc(
                "PKG_RAG_TUTOR.sp_log_chat_interaction",
                [
                    student_id or "anonymous",
                    course_id,
                    lesson_id,
                    user_prompt,
                    ai_response,
                    target_video_sec,
                ],
            )


async def log_chat_interaction_oracle(
    student_id: str,
    course_id: str,
    lesson_id: str,
    user_prompt: str,
    ai_response: str,
    target_video_sec: Optional[int] = None,
) -> bool:
    """
    Ghi nhận nhật ký hội thoại qua PL/SQL Package PKG_RAG_TUTOR.sp_log_chat_interaction.
    Bắt riêng ORA-20001 (trg_prevent_chat_spam) để không làm gián đoạn luồng SSE.
    """
    try:
        await asyncio.to_thread(
            _log_chat_interaction_sync,
            student_id,
            course_id,
            lesson_id,
            user_prompt,
            ai_response,
            target_video_sec,
        )
        return True
    except oracledb.DatabaseError as db_err:
        err_obj = db_err.args[0] if db_err.args else None
        code = getattr(err_obj, "code", None)
        if code == 20001:
            logger.warning(f"[OracleService] Trigger anti-spam (ORA-20001) cho student={student_id}.")
        else:
            logger.warning(f"[OracleService] Không thể ghi log chat vào Oracle: {db_err}")
        return False
    except Exception as exc:
        logger.warning(f"[OracleService] Lỗi bất ngờ khi ghi log chat Oracle: {exc}")
        return False


def _fetch_courses_summary_sync() -> List[Dict[str, Any]]:
    pool = get_oracle_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT course_id, course_name, total_lessons, total_chunks, video_chunks, code_ast_chunks
                FROM v_course_chunk_summary
                ORDER BY course_id
                """
            )
            rows = cur.fetchall()
            return [
                {
                    "course_id": r[0],
                    "course_name": r[1],
                    "total_lessons": int(r[2] or 0),
                    "total_chunks": int(r[3] or 0),
                    "video_chunks": int(r[4] or 0),
                    "code_ast_chunks": int(r[5] or 0),
                }
                for r in rows
            ]


async def fetch_courses_summary() -> List[Dict[str, Any]]:
    return await asyncio.to_thread(_fetch_courses_summary_sync)


def _fetch_students_stats_sync() -> List[Dict[str, Any]]:
    pool = get_oracle_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT student_id, full_name, class_name, total_queries, last_query_at
                FROM v_student_query_stats
                ORDER BY student_id
                """
            )
            rows = cur.fetchall()
            return [
                {
                    "student_id": r[0],
                    "full_name": r[1],
                    "class_name": r[2],
                    "total_queries": int(r[3] or 0),
                    "last_query_at": r[4].isoformat() if r[4] else None,
                }
                for r in rows
            ]


async def fetch_students_stats() -> List[Dict[str, Any]]:
    return await asyncio.to_thread(_fetch_students_stats_sync)


def _fetch_student_chat_history_sync(student_id: str, limit: int = 20) -> Dict[str, Any]:
    pool = get_oracle_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            total_count = cur.callfunc(
                "PKG_RAG_TUTOR.fn_get_student_query_count",
                oracledb.NUMBER,
                [student_id],
            )
            cur.execute(
                """
                SELECT query_id, course_id, lesson_id, user_prompt, ai_response, target_video_sec, created_at
                FROM CHAT_QUERIES
                WHERE student_id = :sid
                ORDER BY created_at DESC
                FETCH FIRST :lim ROWS ONLY
                """,
                {"sid": student_id, "lim": int(max(1, limit))},
            )
            rows = cur.fetchall()
            items = [
                {
                    "query_id": int(r[0]),
                    "course_id": r[1],
                    "lesson_id": r[2],
                    "user_prompt": _read_lob_sync(r[3]),
                    "ai_response": _read_lob_sync(r[4]),
                    "target_video_sec": int(r[5]) if r[5] is not None else None,
                    "created_at": r[6].isoformat() if r[6] else None,
                }
                for r in rows
            ]
            return {
                "student_id": student_id,
                "total_queries": int(total_count or 0),
                "history": items,
            }


async def fetch_student_chat_history(student_id: str, limit: int = 20) -> Dict[str, Any]:
    return await asyncio.to_thread(_fetch_student_chat_history_sync, student_id, limit)

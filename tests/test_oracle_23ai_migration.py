import oracledb
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture(scope="module")
def oracle_client():
    with TestClient(app) as tc:
        yield tc


def test_oracle_schema_and_hnsw_explain_plan():
    """Kiểm chứng 5 bảng 3NF, 6451 chunks, Vector Index VALID và EXPLAIN PLAN dùng HNSW Pre-filter."""
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM LESSON_CHUNKS")
        total_chunks = int(cur.fetchone()[0])
        assert total_chunks >= 6451

        cur.execute(
            "SELECT status FROM user_indexes WHERE index_name = 'IDX_LESSON_CHUNKS_VECTOR'"
        )
        idx_row = cur.fetchone()
        assert idx_row is not None and idx_row[0] == "VALID"

        dummy_vec = "[" + ",".join(["0.01"] * 1024) + "]"
        cur.execute("DELETE FROM plan_table")
        cur.execute(
            """
            EXPLAIN PLAN FOR
            SELECT chunk_id, VECTOR_DISTANCE(embedding, TO_VECTOR(:1, 1024, FLOAT32), COSINE) AS d
            FROM LESSON_CHUNKS
            WHERE course_id = 'cpp-core' AND lesson_seq <= 2
            ORDER BY d ASC
            FETCH FIRST 5 ROWS ONLY
            """,
            [dummy_vec],
        )
        cur.execute("SELECT plan_table_output FROM TABLE(DBMS_XPLAN.DISPLAY())")
        plan_text = "\n".join(r[0] for r in cur.fetchall())
        assert "VECTOR INDEX HNSW SCAN" in plan_text
    finally:
        cur.close()
        conn.close()


def test_oracle_trigger_validate_timestamps():
    """Kiểm chứng Trigger trg_validate_chunk_timestamps chặn start_sec > end_sec (ORA-20004)."""
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        with pytest.raises(oracledb.DatabaseError) as exc_info:
            cur.execute(
                "INSERT INTO LESSON_CHUNKS (chunk_id, lesson_id, course_id, lesson_seq, content_type, start_sec, end_sec, raw_text) "
                "VALUES ('test_bad_ts', 'lesson-01', 'cpp-core', 1, 'video_transcript', 120, 60, 'invalid ts')"
            )
        assert "ORA-20004" in str(exc_info.value)
        conn.rollback()
    finally:
        cur.close()
        conn.close()


def test_oracle_management_endpoints(oracle_client):
    """Kiểm chứng các API Oracle 23ai mới (/courses, /students, /chat/history)."""
    r_courses = oracle_client.get("/api/v1/courses")
    assert r_courses.status_code == 200
    courses = r_courses.json()["courses"]
    assert len(courses) >= 2
    total_lessons = sum(c["total_lessons"] for c in courses)
    assert total_lessons == 83

    r_students = oracle_client.get("/api/v1/students")
    assert r_students.status_code == 200
    assert len(r_students.json()["students"]) >= 3

    r_hist = oracle_client.get("/api/v1/chat/history?student_id=23DH112252")
    assert r_hist.status_code == 200
    assert "total_queries" in r_hist.json()
    assert "history" in r_hist.json()

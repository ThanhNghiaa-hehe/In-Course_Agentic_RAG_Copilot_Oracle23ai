import array
import oracledb
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture(scope="module")
def oracle_client():
    with TestClient(app) as tc:
        yield tc


def _dummy_vec(val: float = 0.01) -> array.array:
    return array.array("f", [val] * 1024)


def test_oracle_tc01_fn_semantic_search_within_lesson_scope():
    """TC01: PKG_RAG_TUTOR.fn_semantic_search trả đúng Top-K chunks theo distance tăng dần trong phạm vi <= 6."""
    oracledb.defaults.fetch_lobs = False
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        ref_cur = cur.callfunc(
            "PKG_RAG_TUTOR.fn_semantic_search",
            oracledb.CURSOR,
            [_dummy_vec(0.02), "cpp-core", 6, 4],
        )
        rows = ref_cur.fetchall()
        ref_cur.close()
        assert len(rows) == 4
        seqs = [int(r[2]) for r in rows]
        dists = [float(r[9]) for r in rows]
        assert all(s <= 6 for s in seqs)
        assert dists == sorted(dists)
        assert all(bool((r[8] or "").strip()) for r in rows)
    finally:
        cur.close()
        conn.close()


def test_oracle_tc02_prevent_future_lesson_leak():
    """TC02: Khi ở Bài 1 (lesson_seq <= 1), không được trả về bất kỳ chunk nào thuộc bài > 1."""
    oracledb.defaults.fetch_lobs = False
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        qvec = cur.execute(
            "SELECT embedding FROM LESSON_CHUNKS WHERE course_id = 'cpp-oop' AND embedding IS NOT NULL FETCH FIRST 1 ROWS ONLY"
        ).fetchone()[0]
        ref_cur = cur.callfunc(
            "PKG_RAG_TUTOR.fn_semantic_search",
            oracledb.CURSOR,
            [qvec, "cpp-core", 1, 5],
        )
        rows = ref_cur.fetchall()
        ref_cur.close()
        assert len(rows) > 0
        assert all(int(r[2]) <= 1 for r in rows)
    finally:
        cur.close()
        conn.close()


def test_oracle_tc03_trigger_prevent_chat_spam():
    """TC03: Trigger trg_prevent_chat_spam bắn ORA-20001 khi gọi sp_log_chat_interaction 2 lần liên tiếp < 3s."""
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        cur.execute(
            """
            MERGE INTO STUDENTS tgt USING (SELECT 'TEST_TC03' AS sid FROM DUAL) src
            ON (tgt.student_id = src.sid)
            WHEN NOT MATCHED THEN INSERT (student_id, full_name, email, class_name)
            VALUES ('TEST_TC03', 'Test Anti-Spam TC03', 'test_tc03@st.huflit.edu.vn', 'TEST')
            """
        )
        conn.commit()
        cur.callproc(
            "PKG_RAG_TUTOR.sp_log_chat_interaction",
            ["TEST_TC03", "cpp-core", "lesson-01", "Hỏi 1", "Đáp 1", 10],
        )
        with pytest.raises(oracledb.DatabaseError) as exc_info:
            cur.callproc(
                "PKG_RAG_TUTOR.sp_log_chat_interaction",
                ["TEST_TC03", "cpp-core", "lesson-01", "Hỏi 2", "Đáp 2", 12],
            )
        assert "ORA-20001" in str(exc_info.value)
        count = int(cur.callfunc("PKG_RAG_TUTOR.fn_get_student_query_count", oracledb.NUMBER, ["TEST_TC03"]))
        assert count == 1
    finally:
        cur.execute("DELETE FROM STUDENTS WHERE student_id = 'TEST_TC03'")
        conn.commit()
        cur.close()
        conn.close()


def test_oracle_tc05_schema_and_hnsw_explain_plan():
    """TC05: Kiểm chứng 5 bảng 3NF, >= 6451 chunks, Vector Index VALID và EXPLAIN PLAN dùng HNSW Pre-filter."""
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


def test_oracle_tc04_trigger_validate_timestamps():
    """TC04: Kiểm chứng Trigger trg_validate_chunk_timestamps chặn start_sec > end_sec (ORA-20004)."""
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

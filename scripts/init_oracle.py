import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import oracledb
from app.config import settings

LESSONS_MANIFEST_PATH = PROJECT_ROOT / "data" / "curriculum" / "lessons_manifest.json"


DDL_TABLES = [
    (
        "COURSES",
        """
        CREATE TABLE COURSES (
            course_id    VARCHAR2(32) PRIMARY KEY,
            course_name  VARCHAR2(255) NOT NULL,
            description  VARCHAR2(1000),
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "LESSONS",
        """
        CREATE TABLE LESSONS (
            lesson_id    VARCHAR2(32) PRIMARY KEY,
            course_id    VARCHAR2(32) NOT NULL,
            lesson_seq   NUMBER NOT NULL,
            lesson_title VARCHAR2(255) NOT NULL,
            video_url    VARCHAR2(500),
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_lessons_course FOREIGN KEY (course_id) REFERENCES COURSES(course_id) ON DELETE CASCADE,
            CONSTRAINT uq_course_lesson_seq UNIQUE (course_id, lesson_seq)
        )
        """,
    ),
    (
        "LESSON_CHUNKS",
        """
        CREATE TABLE LESSON_CHUNKS (
            chunk_id         VARCHAR2(64) PRIMARY KEY,
            lesson_id        VARCHAR2(32) NOT NULL,
            course_id        VARCHAR2(32) NOT NULL,
            lesson_seq       NUMBER NOT NULL,
            content_type     VARCHAR2(32) DEFAULT 'video_transcript'
                             CHECK (content_type IN ('video_transcript', 'code_ast', 'markdown_doc')),
            start_sec        NUMBER DEFAULT 0,
            end_sec          NUMBER DEFAULT 0,
            start_label      VARCHAR2(16),
            end_label        VARCHAR2(16),
            raw_text         CLOB NOT NULL,
            video_title      VARCHAR2(255),
            code_scope       VARCHAR2(128),
            code_language    VARCHAR2(32),
            file_path        VARCHAR2(500),
            start_line       NUMBER,
            end_line         NUMBER,
            context_code     CLOB,
            approx_video_sec NUMBER,
            embedding        VECTOR(1024, FLOAT32),
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_chunks_lesson FOREIGN KEY (lesson_id) REFERENCES LESSONS(lesson_id) ON DELETE CASCADE
        ) TABLESPACE USERS
        """,
    ),
    (
        "STUDENTS",
        """
        CREATE TABLE STUDENTS (
            student_id   VARCHAR2(32) PRIMARY KEY,
            full_name    VARCHAR2(150) NOT NULL,
            email        VARCHAR2(150) UNIQUE NOT NULL,
            class_name   VARCHAR2(50),
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "CHAT_QUERIES",
        """
        CREATE TABLE CHAT_QUERIES (
            query_id         NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            student_id       VARCHAR2(32) NOT NULL,
            course_id        VARCHAR2(32) NOT NULL,
            lesson_id        VARCHAR2(32) NOT NULL,
            user_prompt      CLOB NOT NULL,
            ai_response      CLOB NOT NULL,
            target_video_sec NUMBER,
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_chat_student FOREIGN KEY (student_id) REFERENCES STUDENTS(student_id) ON DELETE CASCADE
        )
        """,
    ),
]


DDL_INDEXES = [
    (
        "IDX_LESSON_CHUNKS_VECTOR",
        """
        CREATE VECTOR INDEX idx_lesson_chunks_vector ON LESSON_CHUNKS(embedding)
        ORGANIZATION INMEMORY NEIGHBOR GRAPH
        DISTANCE COSINE
        TABLESPACE USERS
        """,
    ),
    (
        "IDX_CHUNKS_COURSE_SEQ",
        "CREATE INDEX idx_chunks_course_seq ON LESSON_CHUNKS(course_id, lesson_seq) TABLESPACE USERS",
    ),
    (
        "IDX_CHUNKS_COURSE_TYPE_SEQ",
        "CREATE INDEX idx_chunks_course_type_seq ON LESSON_CHUNKS(course_id, content_type, lesson_seq) TABLESPACE USERS",
    ),
    (
        "IDX_CHAT_STUDENT_TIME",
        "CREATE INDEX idx_chat_student_time ON CHAT_QUERIES(student_id, created_at DESC) TABLESPACE USERS",
    ),
]


DDL_VIEWS = [
    """
    CREATE OR REPLACE VIEW v_course_chunk_summary AS
    SELECT c.course_id, c.course_name,
           COUNT(DISTINCT l.lesson_id) AS total_lessons,
           COUNT(ch.chunk_id) AS total_chunks,
           SUM(CASE WHEN ch.content_type = 'video_transcript' THEN 1 ELSE 0 END) AS video_chunks,
           SUM(CASE WHEN ch.content_type = 'code_ast' THEN 1 ELSE 0 END) AS code_ast_chunks
    FROM COURSES c
    LEFT JOIN LESSONS l ON c.course_id = l.course_id
    LEFT JOIN LESSON_CHUNKS ch ON l.lesson_id = ch.lesson_id
    GROUP BY c.course_id, c.course_name
    """,
    """
    CREATE OR REPLACE VIEW v_student_query_stats AS
    SELECT s.student_id, s.full_name, s.class_name,
           COUNT(q.query_id) AS total_queries,
           MAX(q.created_at) AS last_query_at
    FROM STUDENTS s
    LEFT JOIN CHAT_QUERIES q ON s.student_id = q.student_id
    GROUP BY s.student_id, s.full_name, s.class_name
    """,
]


DDL_PACKAGE_SPEC = """
CREATE OR REPLACE PACKAGE PKG_RAG_TUTOR AS
    FUNCTION fn_semantic_search(
        p_query_vec   IN VECTOR,
        p_course_id   IN VARCHAR2,
        p_max_seq     IN NUMBER,
        p_top_k       IN NUMBER DEFAULT 4
    ) RETURN SYS_REFCURSOR;

    PROCEDURE sp_log_chat_interaction(
        p_student_id  IN VARCHAR2,
        p_course_id   IN VARCHAR2,
        p_lesson_id   IN VARCHAR2,
        p_user_prompt IN CLOB,
        p_ai_response IN CLOB,
        p_video_sec   IN NUMBER
    );

    FUNCTION fn_get_student_query_count(
        p_student_id IN VARCHAR2
    ) RETURN NUMBER;
END PKG_RAG_TUTOR;
"""


DDL_PACKAGE_BODY = """
CREATE OR REPLACE PACKAGE BODY PKG_RAG_TUTOR AS

    FUNCTION fn_semantic_search(
        p_query_vec   IN VECTOR,
        p_course_id   IN VARCHAR2,
        p_max_seq     IN NUMBER,
        p_top_k       IN NUMBER DEFAULT 4
    ) RETURN SYS_REFCURSOR IS
        v_cursor SYS_REFCURSOR;
    BEGIN
        OPEN v_cursor FOR
            SELECT chunk_id, lesson_id, lesson_seq, content_type,
                   start_sec, end_sec, start_label, end_label, raw_text,
                   VECTOR_DISTANCE(embedding, p_query_vec, COSINE) AS distance
            FROM LESSON_CHUNKS
            WHERE course_id = p_course_id
              AND lesson_seq <= p_max_seq
            ORDER BY distance ASC
            FETCH FIRST p_top_k ROWS ONLY;
        RETURN v_cursor;
    EXCEPTION
        WHEN OTHERS THEN
            RAISE_APPLICATION_ERROR(-20002, 'Lỗi trong quá trình tìm kiếm ngữ nghĩa Vector: ' || SQLERRM);
    END fn_semantic_search;

    PROCEDURE sp_log_chat_interaction(
        p_student_id  IN VARCHAR2,
        p_course_id   IN VARCHAR2,
        p_lesson_id   IN VARCHAR2,
        p_user_prompt IN CLOB,
        p_ai_response IN CLOB,
        p_video_sec   IN NUMBER
    ) IS
    BEGIN
        INSERT INTO CHAT_QUERIES (
            student_id, course_id, lesson_id, user_prompt, ai_response, target_video_sec
        ) VALUES (
            p_student_id, p_course_id, p_lesson_id, p_user_prompt, p_ai_response, p_video_sec
        );
        COMMIT;
    EXCEPTION
        WHEN OTHERS THEN
            ROLLBACK;
            RAISE;
    END sp_log_chat_interaction;

    FUNCTION fn_get_student_query_count(
        p_student_id IN VARCHAR2
    ) RETURN NUMBER IS
        v_count NUMBER := 0;
    BEGIN
        SELECT COUNT(*) INTO v_count
        FROM CHAT_QUERIES
        WHERE student_id = p_student_id;
        RETURN v_count;
    END fn_get_student_query_count;

END PKG_RAG_TUTOR;
"""


DDL_TRIGGERS = [
    """
    CREATE OR REPLACE TRIGGER trg_prevent_chat_spam
    BEFORE INSERT ON CHAT_QUERIES
    FOR EACH ROW
    DECLARE
        v_last_time TIMESTAMP;
        v_diff_sec  NUMBER;
    BEGIN
        SELECT MAX(created_at) INTO v_last_time
        FROM CHAT_QUERIES
        WHERE student_id = :NEW.student_id;

        IF v_last_time IS NOT NULL THEN
            v_diff_sec := EXTRACT(DAY FROM (:NEW.created_at - v_last_time)) * 86400
                        + EXTRACT(HOUR FROM (:NEW.created_at - v_last_time)) * 3600
                        + EXTRACT(MINUTE FROM (:NEW.created_at - v_last_time)) * 60
                        + EXTRACT(SECOND FROM (:NEW.created_at - v_last_time));
            IF v_diff_sec < 3.0 THEN
                RAISE_APPLICATION_ERROR(-20001, 'Thao tác quá nhanh! Vui lòng chờ 3 giây giữa hai câu hỏi.');
            END IF;
        END IF;
    END;
    """,
    """
    CREATE OR REPLACE TRIGGER trg_validate_chunk_timestamps
    BEFORE INSERT OR UPDATE ON LESSON_CHUNKS
    FOR EACH ROW
    BEGIN
        IF :NEW.content_type = 'video_transcript' THEN
            IF :NEW.start_sec < 0 OR :NEW.end_sec < :NEW.start_sec THEN
                RAISE_APPLICATION_ERROR(-20004, 'Mốc thời gian video không hợp lệ (start_sec phải <= end_sec).');
            END IF;
        END IF;
    END;
    """,
]


def seed_curriculum_and_students(cursor: oracledb.Cursor) -> None:
    """Seed COURSES, LESSONS từ lessons_manifest.json và dữ liệu mẫu STUDENTS."""
    if LESSONS_MANIFEST_PATH.exists():
        manifest = json.loads(LESSONS_MANIFEST_PATH.read_text(encoding="utf-8"))
        courses_dict = manifest.get("courses", {})

        merge_course_sql = """
            MERGE INTO COURSES tgt
            USING (SELECT :course_id AS cid FROM DUAL) src
            ON (tgt.course_id = src.cid)
            WHEN MATCHED THEN UPDATE SET
                tgt.course_name = :course_name,
                tgt.description = :description
            WHEN NOT MATCHED THEN INSERT (course_id, course_name, description)
                VALUES (:course_id, :course_name, :description)
        """
        merge_lesson_sql = """
            MERGE INTO LESSONS tgt
            USING (SELECT :lesson_id AS lid FROM DUAL) src
            ON (tgt.lesson_id = src.lid)
            WHEN MATCHED THEN UPDATE SET
                tgt.course_id = :course_id,
                tgt.lesson_seq = :lesson_seq,
                tgt.lesson_title = :lesson_title,
                tgt.video_url = :video_url
            WHEN NOT MATCHED THEN INSERT (lesson_id, course_id, lesson_seq, lesson_title, video_url)
                VALUES (:lesson_id, :course_id, :lesson_seq, :lesson_title, :video_url)
        """

        total_lessons = 0
        for cid, cdata in courses_dict.items():
            cname = cdata.get("course_name", cid)
            cdesc = cdata.get("description") or f"Khóa học lập trình {cname}"
            cursor.execute(
                merge_course_sql,
                {"course_id": cid, "course_name": cname, "description": cdesc[:1000]},
            )
            for lesson in cdata.get("lessons", []):
                seq = int(lesson["seq"])
                lid = lesson.get("lesson_id") or f"lesson-{seq:02d}"
                title = lesson.get("title", f"Bài {seq}")
                v_id = lesson.get("youtube_id") or ""
                v_url = f"https://www.youtube.com/watch?v={v_id}" if v_id else lesson.get("video_url", "")
                cursor.execute(
                    merge_lesson_sql,
                    {
                        "lesson_id": lid,
                        "course_id": cid,
                        "lesson_seq": seq,
                        "lesson_title": title[:255],
                        "video_url": (v_url or "")[:500],
                    },
                )
                total_lessons += 1
        print(f"[OracleInit] Đã đồng bộ {len(courses_dict)} khóa học và {total_lessons} bài học từ manifest.")

    sample_students = [
        ("23DH112252", "Trần Thành Nghĩa", "23dh112252@st.huflit.edu.vn", "TH2301"),
        ("SV001", "Nguyễn Minh Khang", "khang.nm@st.huflit.edu.vn", "TH2301"),
        ("anonymous", "Sinh viên Trải nghiệm Playground", "guest@st.huflit.edu.vn", "DEMO"),
    ]
    merge_student_sql = """
        MERGE INTO STUDENTS tgt
        USING (SELECT :student_id AS sid FROM DUAL) src
        ON (tgt.student_id = src.sid)
        WHEN MATCHED THEN UPDATE SET
            tgt.full_name = :full_name,
            tgt.class_name = :class_name
        WHEN NOT MATCHED THEN INSERT (student_id, full_name, email, class_name)
            VALUES (:student_id, :full_name, :email, :class_name)
    """
    for sid, fname, email, cname in sample_students:
        cursor.execute(
            merge_student_sql,
            {"student_id": sid, "full_name": fname, "email": email, "class_name": cname},
        )
    print(f"[OracleInit] Đã seed {len(sample_students)} sinh viên mẫu.")


def init_oracle_schema() -> None:
    print(f"[OracleInit] Kết nối tới Oracle 23ai DSN: {settings.ORACLE_DSN} (user={settings.ORACLE_USER})")
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()
    try:
        cur.execute("SELECT table_name FROM user_tables")
        existing_tables = {row[0].upper() for row in cur.fetchall()}

        for tname, ddl in DDL_TABLES:
            if tname.upper() in existing_tables:
                print(f"  - Bảng {tname} đã tồn tại, bỏ qua CREATE TABLE.")
            else:
                cur.execute(ddl)
                print(f"  + Đã tạo bảng {tname}.")

        cur.execute("SELECT index_name FROM user_indexes")
        existing_indexes = {row[0].upper() for row in cur.fetchall()}
        for iname, ddl in DDL_INDEXES:
            if iname.upper() in existing_indexes:
                print(f"  - Index {iname} đã tồn tại.")
            else:
                cur.execute(ddl)
                print(f"  + Đã tạo Index {iname}.")

        for idx, view_ddl in enumerate(DDL_VIEWS, start=1):
            cur.execute(view_ddl)
            print(f"  + Đã tạo/cập nhật View #{idx}.")

        cur.execute(DDL_PACKAGE_SPEC)
        cur.execute(DDL_PACKAGE_BODY)
        print("  + Đã biên dịch Package PKG_RAG_TUTOR (Spec & Body).")

        for idx, trg_ddl in enumerate(DDL_TRIGGERS, start=1):
            cur.execute(trg_ddl)
            print(f"  + Đã tạo/cập nhật Trigger #{idx}.")

        seed_curriculum_and_students(cur)
        conn.commit()
        print("\n=== KHỞI TẠO SCHEMA & DỮ LIỆU NỀN ORACLE 23AI HOÀN TẤT 100% ===")
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    init_oracle_schema()

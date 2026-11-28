-- ============================================================================
-- Oracle Database 23ai - PL/SQL Package PKG_RAG_TUTOR & Triggers
-- Tác giả: Trần Thành Nghĩa (MSSV: 23DH112252) - HUFLIT
-- ============================================================================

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
/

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
/

-- Trigger 1: Chống spam gửi câu hỏi liên tiếp dưới 3 giây (ORA-20001)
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
/

-- Trigger 2: Kiểm tra tính hợp lệ mốc thời gian video (ORA-20004)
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
/

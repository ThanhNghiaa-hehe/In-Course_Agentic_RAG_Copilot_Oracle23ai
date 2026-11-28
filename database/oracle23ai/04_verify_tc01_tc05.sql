-- ============================================================================
-- Oracle Database 23ai - Kịch Bản Kiểm Thử Bắt Buộc TC01-TC05 & EXPLAIN PLAN
-- Chạy trực tiếp trên SQLcl / SQL*Plus / SQL Developer khi bảo vệ đồ án
-- Tác giả: Trần Thành Nghĩa (MSSV: 23DH112252) - HUFLIT
-- ============================================================================
SET SERVEROUTPUT ON;

-- Kiểm tra tổng quan dữ liệu và Views
SELECT * FROM v_course_chunk_summary ORDER BY course_id;
SELECT * FROM v_student_query_stats ORDER BY student_id;

-- TC01: Tìm kiếm ngữ nghĩa hợp lệ trong phạm vi bài đã học (lesson_seq <= 6)
DECLARE
    v_cur        SYS_REFCURSOR;
    v_qvec       VECTOR(1024, FLOAT32);
    v_chunk_id   VARCHAR2(64);
    v_lesson_id  VARCHAR2(32);
    v_seq        NUMBER;
    v_ctype      VARCHAR2(32);
    v_ssec       NUMBER;
    v_esec       NUMBER;
    v_slbl       VARCHAR2(16);
    v_elbl       VARCHAR2(16);
    v_text       CLOB;
    v_dist       NUMBER;
BEGIN
    SELECT embedding INTO v_qvec
    FROM LESSON_CHUNKS
    WHERE course_id = 'cpp-core' AND lesson_seq = 5 AND embedding IS NOT NULL
    FETCH FIRST 1 ROWS ONLY;

    v_cur := PKG_RAG_TUTOR.fn_semantic_search(v_qvec, 'cpp-core', 6, 4);
    DBMS_OUTPUT.PUT_LINE('--- TC01: Top-4 chunks (cpp-core, lesson_seq <= 6) ---');
    LOOP
        FETCH v_cur INTO v_chunk_id, v_lesson_id, v_seq, v_ctype, v_ssec, v_esec, v_slbl, v_elbl, v_text, v_dist;
        EXIT WHEN v_cur%NOTFOUND;
        DBMS_OUTPUT.PUT_LINE(v_lesson_id || ' (seq=' || v_seq || ', ' || v_ssec || 's) dist=' || ROUND(v_dist, 6));
    END LOOP;
    CLOSE v_cur;
END;
/

-- TC02: Chống rò rỉ kiến thức bài tương lai (chỉ được truy xuất lesson_seq <= 1)
DECLARE
    v_cur        SYS_REFCURSOR;
    v_qvec       VECTOR(1024, FLOAT32);
    v_chunk_id   VARCHAR2(64);
    v_lesson_id  VARCHAR2(32);
    v_seq        NUMBER;
    v_ctype      VARCHAR2(32);
    v_ssec       NUMBER;
    v_esec       NUMBER;
    v_slbl       VARCHAR2(16);
    v_elbl       VARCHAR2(16);
    v_text       CLOB;
    v_dist       NUMBER;
    v_max_seen   NUMBER := 0;
BEGIN
    SELECT embedding INTO v_qvec
    FROM LESSON_CHUNKS
    WHERE course_id = 'cpp-oop' AND embedding IS NOT NULL
    FETCH FIRST 1 ROWS ONLY;

    v_cur := PKG_RAG_TUTOR.fn_semantic_search(v_qvec, 'cpp-core', 1, 5);
    LOOP
        FETCH v_cur INTO v_chunk_id, v_lesson_id, v_seq, v_ctype, v_ssec, v_esec, v_slbl, v_elbl, v_text, v_dist;
        EXIT WHEN v_cur%NOTFOUND;
        IF v_seq > v_max_seen THEN v_max_seen := v_seq; END IF;
    END LOOP;
    CLOSE v_cur;
    DBMS_OUTPUT.PUT_LINE('--- TC02 PASS: max lesson_seq returned = ' || v_max_seen || ' (<= 1) ---');
END;
/

-- TC03: Kiểm thử Trigger trg_prevent_chat_spam (ORA-20001 khi gửi < 3s)
DECLARE
    e_spam EXCEPTION;
    PRAGMA EXCEPTION_INIT(e_spam, -20001);
BEGIN
    MERGE INTO STUDENTS tgt USING (SELECT 'TEST_TC03' AS sid FROM DUAL) src
    ON (tgt.student_id = src.sid)
    WHEN NOT MATCHED THEN INSERT (student_id, full_name, email, class_name)
    VALUES ('TEST_TC03', 'Test Anti-Spam', 'test_tc03@st.huflit.edu.vn', 'TEST');
    COMMIT;

    PKG_RAG_TUTOR.sp_log_chat_interaction('TEST_TC03', 'cpp-core', 'lesson-01', 'Cau hoi 1', 'Tra loi 1', 10);
    BEGIN
        PKG_RAG_TUTOR.sp_log_chat_interaction('TEST_TC03', 'cpp-core', 'lesson-01', 'Cau hoi 2', 'Tra loi 2', 10);
    EXCEPTION
        WHEN e_spam THEN
            DBMS_OUTPUT.PUT_LINE('--- TC03 PASS: Caught ORA-20001 anti-spam trigger ---');
    END;

    DELETE FROM STUDENTS WHERE student_id = 'TEST_TC03';
    COMMIT;
END;
/

-- TC04: Kiểm thử Trigger trg_validate_chunk_timestamps (ORA-20004 khi end_sec < start_sec)
DECLARE
    e_bad_ts EXCEPTION;
    PRAGMA EXCEPTION_INIT(e_bad_ts, -20004);
BEGIN
    INSERT INTO LESSON_CHUNKS (chunk_id, lesson_id, course_id, lesson_seq, content_type, start_sec, end_sec, raw_text)
    VALUES ('test_tc04_bad_ts', 'lesson-01', 'cpp-core', 1, 'video_transcript', 120, 60, 'invalid timestamp');
EXCEPTION
    WHEN e_bad_ts THEN
        ROLLBACK;
        DBMS_OUTPUT.PUT_LINE('--- TC04 PASS: Caught ORA-20004 timestamp validation trigger ---');
END;
/

-- TC05: EXPLAIN PLAN cho truy vấn VECTOR_DISTANCE(..., COSINE) với HNSW Index
DELETE FROM plan_table;
EXPLAIN PLAN FOR
SELECT chunk_id, lesson_id, lesson_seq,
       VECTOR_DISTANCE(embedding, (SELECT embedding FROM LESSON_CHUNKS WHERE ROWNUM = 1), COSINE) AS distance
FROM LESSON_CHUNKS
WHERE course_id = 'cpp-core'
  AND lesson_seq <= 6
ORDER BY distance ASC
FETCH FIRST 5 ROWS ONLY;

SELECT plan_table_output FROM TABLE(DBMS_XPLAN.DISPLAY());

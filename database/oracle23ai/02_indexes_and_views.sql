-- ============================================================================
-- Oracle Database 23ai - Vector Index (HNSW), B-Tree Indexes & Analytical Views
-- Tác giả: Trần Thành Nghĩa (MSSV: 23DH112252) - HUFLIT
-- ============================================================================

-- 1. Chỉ mục Vector In-Memory Neighbor Graph (HNSW) với độ đo Cosine Distance
CREATE VECTOR INDEX idx_lesson_chunks_vector ON LESSON_CHUNKS(embedding)
ORGANIZATION INMEMORY NEIGHBOR GRAPH
DISTANCE COSINE
TABLESPACE USERS;

-- 2. Chỉ mục B-Tree phục vụ Pre-filtering giáo trình & lịch sử hỏi đáp
CREATE INDEX idx_chunks_course_seq ON LESSON_CHUNKS(course_id, lesson_seq) TABLESPACE USERS;
CREATE INDEX idx_chunks_course_type_seq ON LESSON_CHUNKS(course_id, content_type, lesson_seq) TABLESPACE USERS;
CREATE INDEX idx_chat_student_time ON CHAT_QUERIES(student_id, created_at DESC) TABLESPACE USERS;

-- 3. Views thống kê giáo trình & tương tác sinh viên
CREATE OR REPLACE VIEW v_course_chunk_summary AS
SELECT c.course_id, c.course_name,
       COUNT(DISTINCT l.lesson_id) AS total_lessons,
       COUNT(ch.chunk_id) AS total_chunks,
       SUM(CASE WHEN ch.content_type = 'video_transcript' THEN 1 ELSE 0 END) AS video_chunks,
       SUM(CASE WHEN ch.content_type = 'code_ast' THEN 1 ELSE 0 END) AS code_ast_chunks
FROM COURSES c
LEFT JOIN LESSONS l ON c.course_id = l.course_id
LEFT JOIN LESSON_CHUNKS ch ON l.lesson_id = ch.lesson_id
GROUP BY c.course_id, c.course_name;

CREATE OR REPLACE VIEW v_student_query_stats AS
SELECT s.student_id, s.full_name, s.class_name,
       COUNT(q.query_id) AS total_queries,
       MAX(q.created_at) AS last_query_at
FROM STUDENTS s
LEFT JOIN CHAT_QUERIES q ON s.student_id = q.student_id
GROUP BY s.student_id, s.full_name, s.class_name;

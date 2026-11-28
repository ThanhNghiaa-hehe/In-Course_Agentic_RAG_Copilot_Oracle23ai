-- ============================================================================
-- Oracle Database 23ai AI Vector Search RAG Adapter - Schema 5 Bảng Chuẩn 3NF
-- Tác giả: Trần Thành Nghĩa (MSSV: 23DH112252) - HUFLIT
-- Đề tài: STT 23 - Mã đề 22: AI Vector Search trên Oracle Database 23ai
-- ============================================================================

-- 1. BẢNG KHÓA HỌC
CREATE TABLE COURSES (
    course_id    VARCHAR2(32) PRIMARY KEY,
    course_name  VARCHAR2(255) NOT NULL,
    description  VARCHAR2(1000),
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. BẢNG BÀI HỌC
CREATE TABLE LESSONS (
    lesson_id    VARCHAR2(32) PRIMARY KEY,
    course_id    VARCHAR2(32) NOT NULL,
    lesson_seq   NUMBER NOT NULL,
    lesson_title VARCHAR2(255) NOT NULL,
    video_url    VARCHAR2(500),
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_lessons_course FOREIGN KEY (course_id) REFERENCES COURSES(course_id) ON DELETE CASCADE,
    CONSTRAINT uq_course_lesson_seq UNIQUE (course_id, lesson_seq)
);

-- 3. BẢNG PHÂN ĐOẠN BÀI GIẢNG (CHỨA NATIVE VECTOR(1024, FLOAT32) + METADATA ĐA PHƯƠNG THỨC)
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
) TABLESPACE USERS;

-- 4. BẢNG SINH VIÊN
CREATE TABLE STUDENTS (
    student_id   VARCHAR2(32) PRIMARY KEY,
    full_name    VARCHAR2(150) NOT NULL,
    email        VARCHAR2(150) UNIQUE NOT NULL,
    class_name   VARCHAR2(50),
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. BẢNG LỊCH SỬ HỎI ĐÁP CHATBOT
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
);

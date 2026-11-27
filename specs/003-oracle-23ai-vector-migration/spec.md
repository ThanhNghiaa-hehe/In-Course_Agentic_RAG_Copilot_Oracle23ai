# Unified E2E Spec: `003-oracle-23ai-vector-migration`

- **Ngày lập / Phiên bản:** `2026-11-23` (v1)
- **Tác giả Spec:** `Antigravity` (theo blueprint `.agents/skills/oracle-23ai-rag-adapter/SKILL.md`)
- **Trạng thái:** `VERIFIED` (`107 passed in 69.19s`, Oracle 23ai HNSW `VECTOR INDEX HNSW SCAN PRE-FILTER`, 6,451 chunks)
- **Phạm vi tác động (Layers):** `[x] Config/Infra` `[x] Oracle DB Schema & PL/SQL` `[x] Retrieval` `[x] ChatService (Logging)` `[x] API v1 (/health, /courses, /students, /chat/history)` `[x] ETL Scripts`

---

## 1. Constitution Check (`AGENTS.md` & Rigor Invariants)
- [x] **Adapter Pattern (Zero Core Logic Disruption):** Giữ nguyên toàn bộ `IntentRouter`, `CurriculumService`, `EmbeddingService` (`intfloat/multilingual-e5-large` + `jina-reranker-v2-base-multilingual`), `ChatGraph` (4 nodes + LangGraph MemorySaver), CRAG Grader, Pareto Context Sufficiency, Prerequisite Order, và Streaming Guardrails.
- [x] **E5 Asymmetric Prefix Standard:** Giữ nguyên tiền tố `passage: ` khi ETL nạp `LESSON_CHUNKS` và `query: ` khi truy vấn `VECTOR_DISTANCE`.
- [x] **Zero Fake Fallback:** Không mock/giả dữ liệu Oracle; kiểm tra kết nối thật tới container `oracle23ai` (`FREEPDB1`) và chạy `EXPLAIN PLAN` xác nhận sử dụng Vector Index.
- [x] **Test Mock Compatibility:** `OracleVectorClient` giữ tương thích interface `.query_points(...)` và `.scroll(...)` với `RetrievalService(client=...)` để các bộ regression tests dùng mock client không bị gãy.

---

## 2. Chẩn đoán Phạm vi Chuyển đổi (Qdrant → Oracle Database 23ai)

### Điểm cần đồng bộ Schema (`LESSON_CHUNKS`) so với Payload thực tế của RAG
Trong `.agents/skills/oracle-23ai-rag-adapter/SKILL.md`, bảng `LESSON_CHUNKS` định nghĩa 12 cột lõi. Tuy nhiên `RetrievalService` (`app/services/retrieval.py`), `ingest_code.py`, và `ingest_video.py` sử dụng thêm các metadata:
- `video_title` (Video Transcript — phục vụ `deduplicate_temporal_candidates` và nguồn trích dẫn)
- `code_scope`, `code_language`, `file_path`, `start_line`, `end_line`, `context_code`, `approx_video_sec` (Code AST — phục vụ AST Grounding, boilerplate scope filtering, và Phase 2 Code-to-Video Binding).

Do đó, `LESSON_CHUNKS` trên Oracle 23ai phải bao gồm đầy đủ các cột này bên cạnh 12 cột chuẩn 3NF.

---

## 3. Hợp đồng Hành vi End-to-End (E2E Behavioral Contract)

| ID | Lớp / Luồng | Đầu vào | Hành vi Oracle 23ai Adapter | Điều kiện PASS |
|---|---|---|---|---|
| `ORA-01` | Infra & Health | `GET /health` | Kết nối Async Pool (`oracledb`), kiểm tra `LESSON_CHUNKS` count & Vector Index | `status == "healthy"`, `oracle.status == "healthy"`, `total_chunks > 0` |
| `ORA-02` | Hybrid/Vector Search | `POST /api/v1/search` | `OracleVectorClient.query_points` dịch `Prefetch` (`course_id`, `lesson_seq`, `content_type`) sang SQL `VECTOR_DISTANCE(embedding, TO_VECTOR(...), COSINE)` + RRF python-side -> Cross-Encoder + CRAG + Pareto | Trả về `200 OK`, đủ `code_ast` & `video_transcript` kèm `<timestamp>`, không lộ bài tương lai |
| `ORA-03` | Temporal Proximity | `_fetch_temporal_points` | `OracleVectorClient.scroll` dịch filter `(course_id, lesson_seq, content_type, start_sec range)` sang SQL `WHERE ... BETWEEN ...` | Truy xuất đúng chunk theo mốc giây video |
| `ORA-04` | Socratic Chat + PL/SQL Log | `POST /api/v1/chat/stream` | Cuối lượt stream thành công gọi `PKG_RAG_TUTOR.sp_log_chat_interaction`; bắt `ORA-20001` từ `trg_prevent_chat_spam` an toàn | Phát SSE chuẩn và ghi dòng mới vào `CHAT_QUERIES` |
| `ORA-05` | Demo Management APIs | `GET /api/v1/courses`, `/students`, `/chat/history` | Truy vấn `v_course_chunk_summary`, `v_student_query_stats`, `CHAT_QUERIES`, `PKG_RAG_TUTOR.fn_get_student_query_count` | Trả về `200 OK` đúng schema JSON |

---

## 4. Thứ tự Triển khai (Dependency-Ordered Changes)
1. **Infra & Config:** `.env`, `requirements.txt` (`oracledb`), `docker-compose.yml`, `app/config.py`.
2. **Oracle DB Service & Schema:** `scripts/init_oracle.py` (5 bảng 3NF, HNSW + B-Tree Indexes, Views, `PKG_RAG_TUTOR`, 2 Triggers, seed `COURSES`/`LESSONS`/`STUDENTS`) và `app/services/oracle_db.py` (`OracleVectorPool`, `OracleVectorClient`).
3. **App Integration:** `app/main.py` (lifespan + `/health`), `app/services/retrieval.py` (trỏ default client sang `get_oracle_vector_client()`), `app/services/chat.py` (log chat qua `PKG_RAG_TUTOR`), `app/api/v1/oracle.py` + `app/api/v1/__init__.py`.
4. **Data Migration:** `scripts/migrate_to_oracle.py` nạp 83 bài `data/transcripts/*_chunks.json` và 27 file `data/sample_codes/*` vào `LESSON_CHUNKS`.
5. **Test & Verification:** `tests/test_search_api.py` (cập nhật `/health` assert sang `oracle`), kiểm tra `EXPLAIN PLAN`, chạy `pytest`.

---

## 5. Cross-Layer Conflict Matrix

| Thay đổi | Nguy cơ xung đột | Phòng ngừa | Kiểm chứng |
|---|---|---|---|
| Thay `get_async_qdrant_client` bằng `get_oracle_vector_client` trong `RetrievalService` | Các unit test inject `RetrievalService(client=fake_qdrant)` có thể lỗi nếu xóa chữ ký `.query_points` / `.scroll` | Giữ nguyên `RetrievalService(client=...)` gọi `.query_points` và `.scroll`; `OracleVectorClient` implement đúng 2 method này | Chạy toàn bộ regression `pytest` |
| Gọi `sp_log_chat_interaction` cuối `stream_chat` | `trg_prevent_chat_spam` ném `ORA-20001` khi test gửi liên tiếp < 3s | Bắt riêng lỗi `ORA-20001` ở tầng log (log warning, không làm sập SSE stream) | Test gửi chat liên tiếp & kiểm tra `CHAT_QUERIES` |
| `OracleVectorClient.query_points` nhận `SparseVector` prefetch | Oracle 23ai không dùng `Qdrant/bm25` sparse vector | Bỏ qua prefetch `using="sparse"` hoặc kết hợp lexical keyword bonus; ưu tiên `using="dense"` `VECTOR_DISTANCE(..., COSINE)` | `test_search_api.py` + test live `/api/v1/search` |

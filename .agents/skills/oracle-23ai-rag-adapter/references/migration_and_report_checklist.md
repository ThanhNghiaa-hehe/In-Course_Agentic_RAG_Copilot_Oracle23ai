# Checklist Kiểm thử Oracle 23ai & Quy chuẩn Báo cáo HUFLIT

Tài liệu tham chiếu chi tiết đi kèm skill [oracle-23ai-rag-adapter](../SKILL.md) cho đồ án môn *Các Hệ Quản Trị Cơ Sở Dữ Liệu* (HUFLIT — Giảng viên: ThS. Lê Thị Minh Nguyện).

---

## 1. Năm Kịch Bản Kiểm Thử Bắt Buộc (Demo 30/11 & Phụ lục Kiểm chứng)

Theo yêu cầu đề cương `Nganh HTTT_ CNPM DBMS_25_De_Tai_Do_An_Cuoi_Ky.pdf` (Mục 3.1 & Chương 4):

| Mã KB | Kịch bản kiểm thử & Điều kiện đầu vào | Kết quả kỳ vọng trên Oracle 23ai |
| :--- | :--- | :--- |
| `TC01` | Tìm kiếm ngữ nghĩa hợp lệ trong phạm vi bài đã học (`course_id='cpp-core'`, `lesson_seq <= 6`). | `fn_semantic_search` trả Top-K chunks theo `VECTOR_DISTANCE(COSINE)` tăng dần kèm `start_sec`. |
| `TC02` | Chống rò rỉ kiến thức bài tương lai: hỏi khái niệm OOP khi ở Bài 1 (`lesson_seq <= 1`). | Mệnh đề `WHERE course_id = :2 AND lesson_seq <= 1` loại bỏ hoàn toàn các chunk bài sau. |
| `TC03` | Kiểm thử biên Trigger `trg_prevent_chat_spam`: gọi `sp_log_chat_interaction` 2 lần liên tiếp `< 3s` cùng `student_id`. | Oracle ném ngoại lệ `ORA-20001`, thực hiện `ROLLBACK` bảo toàn CSDL. |
| `TC04` | Kiểm thử lỗi dữ liệu Trigger `trg_validate_chunk_timestamps`: chèn chunk `video_transcript` có `end_sec < start_sec`. | Oracle ném ngoại lệ `ORA-20004`, từ chối bản ghi thời gian sai lệch trước khi `COMMIT`. |
| `TC05` | Chạy `EXPLAIN PLAN FOR` cho truy vấn `VECTOR_DISTANCE` trước và sau khi tạo `idx_lesson_chunks_vector` (HNSW) & `idx_chunks_course_seq`. | Chuyển từ `TABLE ACCESS FULL` sang `VECTOR INDEX SCAN` / `Range Scan`, giảm Cost truy vấn (chụp ảnh minh chứng bỏ vào báo cáo). |

---

## 2. Nguyên Tắc Trung Thực Số Liệu (Zero Hallucination)

* Tuyệt đối **không** ghi các con số benchmark độ trễ Oracle 23ai (như `< 20ms`) khi chưa dựng container Oracle 23ai và đo thực tế.
* Phân tách rõ ràng giữa:
  * **Nguyên mẫu đang vận hành:** `83` bài học (`52` `cpp-core` + `31` `cpp-oop`), `faster-whisper` + Silero VAD (`threshold=0.35`, `min_speech_duration_ms=150`, `min_silence_duration_ms=800`, `speech_pad_ms=400`), `CppASTChunker`, `intfloat/multilingual-e5-large` (`@lru_cache(maxsize=512)`), `jinaai/jina-reranker-v2-base-multilingual`, `TimestampWhitelistHTMLParser`, Playground 3 cột.
  * **Tầng chuyển đổi Oracle 23ai:** Lược đồ 5 bảng, Views, Indexes, PL/SQL, Triggers, ETL & API mở rộng.

---

## 3. Quy Chuẩn Xuất Báo Cáo Word HUFLIT (`23_22_TranThanhNghia.docx`)

Đã kiểm chứng 1-to-1 với mẫu `Report_KLTN_1_ Duy - Copy.docx`:
* **Tên file:** `STT_MaDe_HoTenTruongNhom.docx` → `23_22_TranThanhNghia.docx` (bỏ chữ nhóm nếu làm cá nhân).
* **Lề trang:** Phần đầu (`Sec 0, 1`): `T=3.0, B=3.0, L=3.5, R=2.0 cm`; Phần nội dung (`Sec 2`): `T=2.5, B=2.5, L=3.0, R=2.0 cm`.
* **Header & Footer:** Header dùng trường Word `STYLEREF 1 \* MERGEFORMAT` (`Times New Roman 11pt`, đen `#000000`, kẻ ngang bên dưới); Footer chỉ có số trang `13pt` căn giữa (`lowerRoman` ở phần đầu, `decimal` ở nội dung). Trang bìa để trống Header/Footer.
* **Cỡ chữ & Màu sắc:** 100% chữ & sơ đồ màu đen `#000000`; `Heading 1` `15pt` Đậm căn giữa; `Heading 2` `14pt` Đậm; `Heading 3` `13pt` Đậm Nghiêng; Nội dung `Times New Roman 13pt`, giãn dòng `1.5`, thụt đầu dòng `1.27 cm`, gạch đầu dòng `– `.
* **Bảng biểu & Khung Code:** Hàng tiêu đề tô `#D9D9D9` (`13pt` Đậm căn giữa); Bảng Đặc tả Use Case đặt hàng `UseCase ID | UC0x` làm hàng đầu tiên tô `#D9D9D9`; Khung code nền `#F2F2F2`, `Consolas 10pt`, viền đen.
* **Sơ đồ UML/ERD/Kiến trúc:** Xuất 300 DPI nền trắng nét đen (không màu mè, không nền tối AI slop); kiểm tra cuối cùng bằng `validate_docx.py` và Microsoft Word COM (`TablesOfContents.Update()`, `Fields.Update()`).

---

## 4. Kinh Nghiệm Vận Hành Thực Tế & Bảng Số Đo Đối Chiếu (`2026-11-28`)

### 4.1. Quy tắc kỹ thuật đã kiểm chứng trên Oracle Database 23ai Free
* **Volume & Container:** Container `oracle23ai` sử dụng Docker external named volume `oracle-data` (đã ghim trong `docker-compose.yml`). Chỉ dùng `docker start/stop oracle23ai`, **không** `docker compose down -v` hoặc recreate mất dữ liệu.
* **CLOB & ETL Đồng bộ:** Luôn đặt `oracledb.defaults.fetch_lobs = False` trong `get_oracle_pool()`. Khi nguồn transcript thay đổi, chạy `python scripts/migrate_to_oracle.py --sync-changed` (chuẩn hóa NFC + `MERGE INTO`, chỉ drop/rebuild `idx_lesson_chunks_vector` khi số chunk đổi `>= 500`).
* **Đo `EXPLAIN PLAN` Trước/Sau HNSW:** Trong Python, mở kết nối riêng `stmtcachesize=0` với `TO_VECTOR(:qvec, 1024, FLOAT32)` để tránh lỗi `ORA-00900` do statement cache bị invalidate ngay sau `DROP INDEX`. Luôn tái tạo `idx_lesson_chunks_vector` trong khối `finally:` và xác nhận `status = 'VALID'`.
* **Trigger Anti-Spam & Playground UI:** `playground.html` đã tích hợp dropdown chọn sinh viên (`#oracle-student-select`, mặc định `23DH112252`) và modal **Lịch sử Oracle** (`GET /api/v1/chat/history` + nút tua video *Zero Auto-Seek*). Khi demo lưu lịch sử liên tiếp, gửi câu cách nhau `> 3 giây` để không kích hoạt `ORA-20001`.
* **Quyết định Kiến trúc RRF:** Giữ RRF đa phương thức (`video_transcript` + `code_ast`) trong `app/services/oracle_db.py` kết hợp Jina Reranker v2 INT8; **không** thêm Oracle Text Hybrid trước Demo 30/11 vì bản Dense-only đã đạt sát Qdrant (`-0.5%` CRAG), tránh rủi ro tokenizer ký tự C++ (`++`, `<<`, `>>`, `&`).

### 4.2. Số đo thực nghiệm xác nhận (`2026-11-28`, `6,451` chunks, `83` bài học)
* **`TC01`–`TC05` (`scripts/verify_oracle_tc01_tc05.py`):** **5/5 PASS**. Toàn kho `6,451` chunks chuyển từ `TABLE ACCESS FULL` (Cost `6922 (1)`, **`50.54 ms`**) → `VECTOR INDEX HNSW SCAN IN-FILTER` (Cost `5755 (1)`, **`12.43 ms`**, nhanh hơn **`4.07x`**); truy vấn pre-filter `seq <= 6` (`312` chunks) chuyển Cost `304 (1)` → `288 (1)` (`VECTOR INDEX HNSW SCAN PRE-FILTER`).
* **Pytest (`tests/`):** **`162/163 PASSED`** (`6/6` `test_oracle_23ai_migration.py` PASS; `1` ca biên `test_intent_router_out_of_scope` `"dự báo thời tiết hôm nay"` trùng khớp với bản gốc `v-qdrant-baseline`).
* **Stage 11 Golden 200 (Oracle 23ai vs Qdrant Cloud):** Router `94.0%` vs `94.0%` | CRAG `91.0%` vs `91.5%` | Timestamp Safety `91.5%` vs `91.5%` | Avg Latency **`1070.4 ms`** vs `1256.6 ms` (nhanh hơn `186.2 ms`).
* **Multi-Turn 50 Sessions / 222 Turns (`--mode retrieval`):** Intent `97.30%` | Retrieval **`94.59%`** (Qdrant `92.79%`) | ARR `96.81%` | SRP `100.00%` | Strict WHR **`63.51%`** (Qdrant `53.15%`) | Mean `3794.16 ms` (Qdrant `860.56 ms`).
* **Live E2E Matrix `--suite all` (`13 suites / 66 turns`, Kaggle `socratic-lora`):** **`10/13 suites PASS`**, **`63/66 turns PASS (95.5%)`** (Qdrant `62/66` — `93.9%`), Critic Health `90–97/100`, Socratic `100.0%`.
* **Replay 4 phiên Playground thực tế (`17` lượt):** Oracle `92–100/100` vs Qdrant `83–100/100`, `100%` trùng `intent` và `Socratic`.

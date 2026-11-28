# Báo Cáo Kiểm Chứng Thực Tế Oracle Database 23ai (`TC01`–`TC05` & `EXPLAIN PLAN`)

- **Thời điểm kiểm chứng:** `2026-11-28 18:40:45`
- **DSN:** `127.0.0.1:1521/FREEPDB1`
- **Thống kê dữ liệu thực tế:** `2` khóa học, `83` bài học, `6451` chunks (`0` embedding NULL), `IDX_LESSON_CHUNKS_VECTOR = VALID`.

## 1. Kết quả 5 Kịch Bản Kiểm Thử Bắt Buộc (`TC01`–`TC05`)

| Mã KB | Kịch bản kiểm thử | Kết quả thực tế đo được | Trạng thái |
| :--- | :--- | :--- | :---: |
| `TC01` | Semantic Search hợp lệ trong phạm vi bài học (lesson_seq <= 6) | Trả `4` dòng, `lesson_seq=[6, 6, 6, 6]`, `distance=[0.108676, 0.116702, 0.116928, 0.118995]` | PASS |
| `TC02` | Chống rò rỉ bài tương lai (lesson_seq <= 1 khi hỏi OOP) | Trả `5` dòng, `max(lesson_seq)=1` (<= 1, 0% rò rỉ) | PASS |
| `TC03` | Trigger trg_prevent_chat_spam chặn gửi < 3s (ORA-20001) | Bắt ngoại lệ `ORA-20001: Thao tác quá nhanh! Vui lòng chờ 3 giây giữa hai câu hỏi.`, chỉ ghi `1` dòng hợp lệ | PASS |
| `TC04` | Trigger trg_validate_chunk_timestamps chặn end_sec < start_sec (ORA-20004) | Bắt ngoại lệ `ORA-20004: Mốc thời gian video không hợp lệ (start_sec phải <= end_sec).` và `ROLLBACK` sạch | PASS |
| `TC05` | EXPLAIN PLAN & Latency Trước vs Sau HNSW Vector Index | Toàn bộ 6.451 chunks: `TABLE ACCESS FULL` (Cost `6922   (1)`, `50.54 ms`) -> `VECTOR INDEX HNSW SCAN` (Cost `5755   (1)`, `12.43 ms`, nhanh hơn `4.07x`); In-course `seq <= 6`: Cost `304   (1)` -> `288   (1)` (`VECTOR INDEX HNSW SCAN PRE-FILTER`) | PASS |

## 2. Minh Chứng `EXPLAIN PLAN` Trước và Sau Khi Tạo Chỉ Mục HNSW (`TC05`)

### 2.1. Toàn bộ kho tri thức (`6.451` chunks): `TABLE ACCESS FULL` -> `VECTOR INDEX HNSW SCAN`
- **Trước HNSW:** Cost `6922   (1)`, Avg `50.54 ms` (`[50.78, 49.06, 57.37, 39.54, 55.94]`)
```text
Plan hash value: 1837460433
 
-------------------------------------------------------------------------------------------------
| Id  | Operation               | Name          | Rows  | Bytes |TempSpc| Cost (%CPU)| Time     |
-------------------------------------------------------------------------------------------------
|   0 | SELECT STATEMENT        |               |     5 |   355 |       |  6922   (1)| 00:00:01 |
|*  1 |  COUNT STOPKEY          |               |       |       |       |            |          |
|   2 |   VIEW                  |               |  5921 |   410K|       |  6922   (1)| 00:00:01 |
|*  3 |    SORT ORDER BY STOPKEY|               |  5921 |    23M|    46M|  6922   (1)| 00:00:01 |
|*  4 |     TABLE ACCESS FULL   | LESSON_CHUNKS |  5921 |    23M|       |  1775   (1)| 00:00:01 |
-------------------------------------------------------------------------------------------------
 
Predicate Information (identified by operation id):
---------------------------------------------------
 
   1 - filter(ROWNUM<=5)
   3 - filter(ROWNUM<=5)
   4 - filter("EMBEDDING" /*+ LOB_BY_VALUE */  /*+ LOB_INLINE */  IS NOT NULL)
 
Note
-----
   - dynamic statistics used: dynamic sampling (level=2)
```

- **Sau HNSW:** Cost `5755   (1)`, Avg `12.43 ms` (`[14.71, 11.27, 12.82, 13.91, 9.44]`)
```text
Plan hash value: 2108856262
 
-------------------------------------------------------------------------------------------------------------------------
| Id  | Operation                            | Name                     | Rows  | Bytes |TempSpc| Cost (%CPU)| Time     |
-------------------------------------------------------------------------------------------------------------------------
|   0 | SELECT STATEMENT                     |                          |     5 |   355 |       |  5755   (1)| 00:00:01 |
|*  1 |  COUNT STOPKEY                       |                          |       |       |       |            |          |
|   2 |   VIEW                               |                          |  5921 |   410K|       |  5755   (1)| 00:00:01 |
|*  3 |    SORT ORDER BY STOPKEY             |                          |  5921 |    23M|    46M|  5755   (1)| 00:00:01 |
|*  4 |     TABLE ACCESS BY INDEX ROWID      | LESSON_CHUNKS            |  5921 |    23M|       |   602   (0)| 00:00:01 |
|   5 |      VECTOR INDEX HNSW SCAN IN-FILTER| IDX_LESSON_CHUNKS_VECTOR |  5921 |    23M|       |   602   (0)| 00:00:01 |
|   6 |       VIEW                           | VW_HIJ_8466ACFB          |     1 |       |       |     1   (0)| 00:00:01 |
|*  7 |        TABLE ACCESS BY USER ROWID    | LESSON_CHUNKS            |     1 |  4114 |       |     1   (0)| 00:00:01 |
-------------------------------------------------------------------------------------------------------------------------
 
Predicate Information (identified by operation id):
---------------------------------------------------
 
   1 - filter(ROWNUM<=5)
   3 - filter(ROWNUM<=5)
   4 - filter("LESSON_CHUNKS"."EMBEDDING" /*+ LOB_BY_VALUE */  /*+ LOB_INLINE */  IS NOT NULL)
   7 - filter("LESSON_CHUNKS"."EMBEDDING" /*+ LOB_BY_VALUE */  /*+ LOB_INLINE */  IS NOT NULL)
 
Note
-----
   - dynamic statistics used: dynamic sampling (level=2)
```

### 2.2. Truy vấn kèm Pre-filter (`course_id = 'cpp-core' AND lesson_seq <= 6`, 312 chunks)
- **Trước HNSW (`B-TREE RANGE SCAN + EXACT SORT`):** Cost `304   (1)`, Avg `7.25 ms`
```text
Plan hash value: 2943527761
 
---------------------------------------------------------------------------------------------------------------------
| Id  | Operation                              | Name                       | Rows  | Bytes | Cost (%CPU)| Time     |
---------------------------------------------------------------------------------------------------------------------
|   0 | SELECT STATEMENT                       |                            |     5 |   355 |   304   (1)| 00:00:01 |
|*  1 |  COUNT STOPKEY                         |                            |       |       |            |          |
|   2 |   VIEW                                 |                            |   312 | 22152 |   304   (1)| 00:00:01 |
|*  3 |    SORT ORDER BY STOPKEY               |                            |   312 | 27768 |   304   (1)| 00:00:01 |
|   4 |     TABLE ACCESS BY INDEX ROWID BATCHED| LESSON_CHUNKS              |   312 | 27768 |   303   (0)| 00:00:01 |
|*  5 |      INDEX RANGE SCAN                  | IDX_CHUNKS_COURSE_TYPE_SEQ |    30 |       |    38   (0)| 00:00:01 |
---------------------------------------------------------------------------------------------------------------------
 
Predicate Information (identified by operation id):
---------------------------------------------------
 
   1 - filter(ROWNUM<=5)
   3 - filter(ROWNUM<=5)
   5 - access("COURSE_ID"='cpp-core' AND "LESSON_SEQ"<=6)
       filter("LESSON_SEQ"<=6)
 
Note
-----
   - dynamic statistics used: dynamic sampling (level=2)
```

- **Sau HNSW (`VECTOR INDEX HNSW SCAN PRE-FILTER`):** Cost `288   (1)`, Avg `20.93 ms`
```text
Plan hash value: 4274302719
 
------------------------------------------------------------------------------------------------------------------------------------------------------------------
| Id  | Operation                             | Name                                                             | Rows  | Bytes |TempSpc| Cost (%CPU)| Time     |
------------------------------------------------------------------------------------------------------------------------------------------------------------------
|   0 | SELECT STATEMENT                      |                                                                  |     5 |   355 |       |   288   (1)| 00:00:01 |
|*  1 |  COUNT STOPKEY                        |                                                                  |       |       |       |            |          |
|   2 |   VIEW                                |                                                                  |   312 | 22152 |       |   288   (1)| 00:00:01 |
|*  3 |    SORT ORDER BY STOPKEY              |                                                                  |   312 |  1282K|  2504K|   288   (1)| 00:00:01 |
|*  4 |     TABLE ACCESS BY INDEX ROWID       | LESSON_CHUNKS                                                    |   312 |  1282K|       |    11   (0)| 00:00:01 |
|   5 |      VECTOR INDEX HNSW SCAN PRE-FILTER| IDX_LESSON_CHUNKS_VECTOR                                         |   312 |  1282K|       |    11   (0)| 00:00:01 |
|   6 |       VIEW                            | VW_HPJ_A6B542CE                                                  |   312 |  7800 |       |    11   (0)| 00:00:01 |
|*  7 |        HASH JOIN OUTER                |                                                                  |   312 | 17784 |       |    11   (0)| 00:00:01 |
|*  8 |         INDEX RANGE SCAN              | IDX_CHUNKS_COURSE_SEQ                                            |   312 | 13416 |       |     4   (0)| 00:00:01 |
|   9 |         TABLE ACCESS FULL             | VECTOR$IDX_LESSON_CHUNKS_VECTOR$73161_73365_0$HNSW_ROWID_VID_MAP |  6451 | 90314 |       |     7   (0)| 00:00:01 |
------------------------------------------------------------------------------------------------------------------------------------------------------------------
 
Predicate Information (identified by operation id):
---------------------------------------------------
 
   1 - filter(ROWNUM<=5)
   3 - filter(ROWNUM<=5)
   4 - filter("LESSON_CHUNKS"."COURSE_ID"='cpp-core' AND "LESSON_CHUNKS"."LESSON_SEQ"<=6)
   7 - access("LESSON_CHUNKS".ROWID="VTIX_RIDVID"."BASE_TABLE_ROWID"(+))
   8 - access("LESSON_CHUNKS"."COURSE_ID"='cpp-core' AND "LESSON_CHUNKS"."LESSON_SEQ"<=6)
 
Note
-----
   - dynamic statistics used: dynamic sampling (level=2)
   - this is an adaptive plan
```
## 3. Đối Chiếu Định Lượng Stage 11 Golden 200 (Qdrant Cloud vs. Oracle 23ai)

- **Pytest Regression (`tests/`):** **`162/163 PASSED`** (trong đó `6/6` kiểm thử chuyên biệt Oracle 23ai PASS; `1` ca biên `test_intent_router_out_of_scope` trên câu `"dự báo thời tiết hôm nay"` tồn tại giống hệt ở bản gốc `v-qdrant-baseline`).

| Chỉ số khảo thí (200 câu) | Qdrant Cloud (`2026-11-27`) | Oracle Database 23ai (`2026-11-28`) | Chênh lệch |
| :--- | :---: | :---: | :---: |
| **Router Accuracy** | `94.0%` (`188/200`) | `94.0%` (`188/200`) | `0.0%` |
| **CRAG Grader Precision** | `91.5%` (`183/200`) | `91.0%` (`182/200`) | `-0.5%` |
| **Timestamp Safety** | `91.5%` (`183/200`) | `91.5%` (`183/200`) | `+0.0%` |
| **Timestamp Strict (Tier 1)** | `85.0%` (`170/200`) | `83.0%` (`166/200`) | `-2.0%` |
| **Độ trễ trung bình E2E** | `1256.6 ms` | `1070.4 ms` | `-186.2 ms` |

## 4. Kiểm Chứng Live End-to-End (FastAPI + Oracle 23ai + Kaggle `socratic-lora`)

- **`GET /health`:** `status=healthy`, `backend=oracle23ai`, `total_chunks=6451`, `vector_index_status=VALID`.
- **API quản trị Oracle 23ai:** `/api/v1/courses` (`2` khóa, `83` bài), `/api/v1/students` (`3` sinh viên).
- **Live SSE `POST /api/v1/chat/stream` (`socratic-lora`, `course_id="cpp-core"`, `lesson_seq=6`, `student_id="23DH112252"`):**
  - Câu hỏi: `"Vòng lặp for trong C++ hoạt động như thế nào?"`.
  - `retrieval_status`: `grounded` | `TTFT`: `5286.1 ms` | `Total`: `22845.3 ms`.
  - Tuân thủ Socratic (`?`, không rò rỉ `#include` + `int main()`, có thẻ `<timestamp sec="...">`).
  - Ghi log qua `PKG_RAG_TUTOR.sp_log_chat_interaction`: `CHAT_QUERIES` của `23DH112252` tăng `2 -> 3` (`query_id=42`).

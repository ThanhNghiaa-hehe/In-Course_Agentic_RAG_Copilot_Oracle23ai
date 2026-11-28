# Đối Chiếu Replay Các Kịch Bản Playground Thực Tế: Oracle 23ai vs. Qdrant Cloud

- **Thời điểm chạy replay Qdrant:** `2026-11-28 23:21:21`
- **Qdrant Collection:** `In-Course_Agentic_RAG_Copilot` (`points_count=6451`)

## 1. Tổng Quan Theo Từng Phiên (Session Health & Socratic)

| Phiên | Số lượt | Oracle Health | Qdrant Health | Oracle Socratic | Qdrant Socratic | Oracle TTFT TB | Qdrant TTFT TB |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `session_r5l974u4mx0l6v2e` | 5 | **92/100** | **98/100** | 100.0% | 100.0% | 6370 ms | 2843 ms |
| `session_8fyl7gg8mx0lbvkb` | 6 | **100/100** | **100/100** | 100.0% | 100.0% | 2743 ms | 1870 ms |
| `session_vnglwr0fmx0lodci` | 3 | **92/100** | **88/100** | 100.0% | 100.0% | 3959 ms | 4314 ms |
| `session_53kjwaiumx0lrcz1` | 3 | **92/100** | **83/100** | 100.0% | 100.0% | 4929 ms | 4251 ms |

## 2. Đối Chiếu Chi Tiết Từng Lượt (Turn-by-Turn)

### Phiên `session_r5l974u4mx0l6v2e` (`logs/playground_debug/session_session_r5l974u4mx0l6v2e_20261128_225408.json`)

| Turn | Bài | Prompt | Oracle (`intent / status / score / ts`) | Qdrant (`intent / status / score / ts`) |
| :---: | :---: | :--- | :--- | :--- |
| T1 | cpp-core L6 | xin chào | `chit_chat` / `grounded` (`100`) ts=[] | `chit_chat` / `grounded` (`100`) ts=[] |
| T2 | cpp-core L6 | vòng lặp for trong c++ hoạt động như thế nào | `course_query` / `grounded` (`90`) ts=['03:16(L6)', '05:50(L6)', '02:26(L6)'] warn=1 | `course_query` / `grounded` (`100`) ts=['03:16(L6)', '05:50(L6)', '02:26(L6)'] warn=0 |
| T3 | cpp-core L2 | giải thích cấu trúc stack và hàm khởi tạo construtor | `course_query` / `out_of_lesson` (`90`) ts=[] warn=1 | `course_query` / `out_of_lesson` (`100`) ts=[] warn=0 |
| T4 | cpp-core L2 | trước tiên là stack trước | `course_query` / `out_of_lesson` (`90`) ts=[] warn=1 | `course_query` / `out_of_lesson` (`100`) ts=[] warn=0 |
| T5 | cpp-core L2 | nếu về constructor thì sao | `course_query` / `out_of_lesson` (`90`) ts=[] warn=1 | `course_query` / `out_of_lesson` (`90`) ts=[] warn=1 |

### Phiên `session_8fyl7gg8mx0lbvkb` (`logs/playground_debug/session_session_8fyl7gg8mx0lbvkb_20261128_230340.json`)

| Turn | Bài | Prompt | Oracle (`intent / status / score / ts`) | Qdrant (`intent / status / score / ts`) |
| :---: | :---: | :--- | :--- | :--- |
| T1 | cpp-oop L53 | đoạn đầu khoảng phút thứ 4 giảng gì\ | `course_query` / `grounded` (`100`) ts=['03:04(L53)', '04:46(L53)', '05:50(L53)', '03:48(L53)'] | `course_query` / `grounded` (`100`) ts=['03:04(L53)', '04:46(L53)', '05:50(L53)', '03:48(L53)'] |
| T2 | cpp-oop L53 | còn phút thứ 6 thì sao | `course_query` / `grounded` (`100`) ts=['05:24(L53)', '04:46(L53)', '06:13(L53)', '05:50(L53)'] | `course_query` / `grounded` (`100`) ts=['05:24(L53)', '04:46(L53)', '06:13(L53)', '05:50(L53)'] |
| T3 | cpp-oop L53 | chỗ này đang dạy gì | `course_query` / `grounded` (`100`) ts=['10:38(L53)', '09:54(L53)', '11:20(L53)'] | `course_query` / `grounded` (`100`) ts=['10:38(L53)', '09:54(L53)', '11:20(L53)'] |
| T4 | cpp-oop L53 | tôi muốn học con trỏ thì xem bài nào | `course_query` / `out_of_lesson` (`100`) ts=[] | `course_query` / `out_of_lesson` (`100`) ts=[] |
| T5 | cpp-oop L53 | tôi đã học về mảng 1 chiều, giờ đang bắt đầu học con trỏ | `course_query` / `out_of_lesson` (`100`) ts=[] | `course_query` / `out_of_lesson` (`100`) ts=[] |
| T6 | cpp-oop L53 | tôi muốn bắt đầu với lý thuyết trước và bài tập sau, bài học nào  | `course_query` / `out_of_lesson` (`100`) ts=[] | `course_query` / `out_of_lesson` (`100`) ts=[] |

### Phiên `session_vnglwr0fmx0lodci` (`logs/playground_debug/session_session_vnglwr0fmx0lodci_20261128_230605.json`)

| Turn | Bài | Prompt | Oracle (`intent / status / score / ts`) | Qdrant (`intent / status / score / ts`) |
| :---: | :---: | :--- | :--- | :--- |
| T1 | cpp-core L11 | tôi viết for(int i=0; i<=n; i++) cout << │ Giải thích lỗi truy cậ | `course_query` / `grounded` (`90`) ts=['08:40(L11)', '05:50(L6)', '08:16(L11)'] warn=1 | `course_query` / `grounded` (`90`) ts=['05:12(L11)', '03:30(L11)', '05:50(L6)'] warn=1 |
| T2 | cpp-core L11 | vậy đưa mã giả ngắn gọn thôi cũng được | `course_query` / `grounded` (`85`) ts=['09:27(L4)'] warn=1 | `course_query` / `grounded` (`75`) ts=['04:32(L9)', '38:32(L7)', '09:27(L4)'] warn=2 |
| T3 | cpp-core L11 | viết cho tôi thuật toán đi đà lạt | `out_of_scope` / `grounded` (`100`) ts=[] | `out_of_scope` / `grounded` (`100`) ts=[] |

### Phiên `session_53kjwaiumx0lrcz1` (`logs/playground_debug/session_session_53kjwaiumx0lrcz1_20261128_230828.json`)

| Turn | Bài | Prompt | Oracle (`intent / status / score / ts`) | Qdrant (`intent / status / score / ts`) |
| :---: | :---: | :--- | :--- | :--- |
| T1 | cpp-core L9 | Tại sao trong hàm void tang(int x) { x++; } khi gọi tang(a) ở ngo | `course_query` / `grounded` (`85`) ts=['27:21(L8)', '30:23(L8)', '09:54(L8)'] warn=1 | `course_query` / `grounded` (`75`) ts=['09:54(L8)', '05:15(L8)', '30:23(L8)'] warn=2 |
| T2 | cpp-core L27 | Code tìm kiếm nhị phân của tôi viết while (l < r) với mid = (l +  | `course_query` / `grounded` (`100`) ts=['12:40(L25)', '38:34(L27)', '11:51(L25)'] warn=0 | `course_query` / `grounded` (`85`) ts=['12:40(L25)', '11:51(L25)', '06:46(L25)'] warn=1 |
| T3 | cpp-oop L53 | Tại sao khi nạp chồng toán tử nhập >> và xuất << bằng hàm friend  | `course_query` / `grounded` (`90`) ts=['72:07(L53)', '00:45(L53)', '63:54(L53)'] warn=1 | `course_query` / `out_of_lesson` (`90`) ts=[] warn=1 |

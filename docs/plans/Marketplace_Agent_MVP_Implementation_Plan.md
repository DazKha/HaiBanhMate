# Kế hoạch triển khai Marketplace Agent MVP

**Owner** — Lê Minh Kha
**Ngày lập** — 28/11/2026
**Trạng thái** — Kế hoạch sẵn sàng triển khai. Code và kết quả evaluation đang chờ thực hiện.

## 1. Kết quả cần bàn giao

Một ứng dụng local có một màn hình chat, nhận tin buyer/seller, hiểu lịch sử, giữ state và memory, dùng năm tool mock và hỗ trợ một hành trình từ tìm xe đến lịch xem xe đã xác nhận. Buyer và seller có thể trao đổi trực tiếp sau khi kết nối. Agent giúp tìm kiếm, làm rõ thông tin và phối hợp hành động.

Bộ bàn giao gồm source code, dữ liệu mẫu, JSON schemas, README, evaluation report và decision log phục vụ presentation. Lịch xem xe là mốc của demo. Cải thiện conversion là giả thuyết cần dữ liệu pilot.

## 2. Quyết định triển khai đã chọn

| Thành phần | Lựa chọn |
|---|---|
| UI | Streamlit với chat, chọn vai demo, listing results và vùng thu gọn xem state/events |
| Agent orchestration | LangGraph, một agent với bốn node |
| Model | Một OpenAI model hỗ trợ structured output và tool calling. Tên model cấu hình được |
| Schema | TypedDict cho graph state, Pydantic cho dữ liệu nghiệp vụ và validation |
| Persistence | SQLite checkpointer lưu graph state theo thread_id |
| Marketplace | JSON fixture cho listing. SQLite lưu bridge và booking thực sự được mock tool tạo |
| Unit | Một conversation_id ánh xạ một lead/thread. Một active listing tại mỗi thời điểm |
| Evaluation | Script gọi cùng graph với UI, mỗi case dùng dữ liệu và thread độc lập |

Graph state là nguồn hiện hành cho nhu cầu và tiến độ lead. Raw messages và event records phục vụ audit. Bridge và booking records giữ kết quả hành động qua lần chạy lại. Metadata trong fixture xác định participant ID và channel visibility. Vai buyer/seller được truyền vào như dữ liệu ứng dụng.

## 3. Graph tối thiểu

| Node | Việc thực hiện | Kết quả |
|---|---|---|
| update_state | Đọc input mới và state, trích xuất thay đổi có nguồn, validate rồi cập nhật | Nhu cầu, active listing, câu hỏi, rủi ro, pending confirmations |
| agent | Đọc state, summary và recent context, chọn trả lời hoặc tool | Tool call hoặc phản hồi có audience, next action và lý do ngắn |
| execute_tools | Kiểm tra điều kiện, chạy hàm mock, ghi kết quả và cập nhật trường do tool sở hữu | Tool result, channel/booking IDs, events. Sau đó quay lại agent |
| finalize | Lưu thông tin cuối lượt, cập nhật summary khi cần và kết thúc | Phản hồi, state đã checkpoint và trace của lượt |

Luồng đi từ update_state đến agent. Agent gọi execute_tools khi cần, sau đó đọc kết quả. Khi đã có phản hồi, chuyển finalize. Có giới hạn số vòng và xử lý lỗi rõ ràng. ID và trạng thái hoàn thành của hành động lấy từ tool result. Thông tin mới làm thay đổi listing, giờ hoặc địa điểm phải cập nhật xác nhận liên quan.

## 4. Thứ tự thực hiện

Các khoảng thời gian dưới đây là ước lượng làm việc tập trung. Điều chỉnh theo lỗi thực tế và giữ khoảng đệm trước hạn nộp.

### Bước 1 — Contracts và fixtures, khoảng 1–1,5 giờ

- [ ] Tạo cấu trúc project, dependency manifest và cấu hình model.
- [ ] Định nghĩa input có conversation_id, message_id, sender, recipient/channel, timestamp và text.
- [ ] Định nghĩa state với participants, stage, constraints, active listing, open questions, risks, pending confirmations, next action và summary.
- [ ] Giá trị quan trọng giữ source_message_id và trạng thái reported/verified khi có.
- [ ] Khôi phục nguyên văn ba hội thoại từ đề thành JSONL. Ghi rõ các ID, channel và listing bổ sung trong metadata fixture.
- [ ] Seed khoảng 6–8 listing đủ để có lựa chọn trong ngân sách, xe vượt ngân sách, xe không còn và xe có thông tin giấy tờ cần làm rõ.
- [ ] Gắn nhãn tám checkpoint trước khi chạy agent.

**Hoàn thành khi** fixture đọc được, schema validate được và mỗi checkpoint có expected fields cùng allowed next actions.

### Bước 2 — Luồng chat đến tìm xe, khoảng 2–3 giờ

- [ ] Tạo SQLite checkpointer và graph với update_state, agent, execute_tools, finalize.
- [ ] Implement search_listings, get_listing_detail và log_event.
- [ ] Tìm kiếm thực hiện lọc trên fixture. Giữ đúng hard constraint và giải thích tiêu chí chưa được API hỗ trợ.
- [ ] Tạo UI chat tối thiểu và vùng state/events thu gọn.
- [ ] Chạy một lượt dùng model thật từ input đến state update và search result.
- [ ] Đổi ngân sách, gửi lượt tiếp theo rồi mở lại lead để kiểm tra state đã lưu.

**Hoàn thành khi** có thể chat tìm xe, đổi nhu cầu và tiếp tục đúng lead sau khi mở lại ứng dụng.

### Bước 3 — Bridge và booking, khoảng 2–2,5 giờ

- [ ] Implement create_chat_bridge và book_appointment với kết quả lưu trong SQLite.
- [ ] Kiểm tra đúng buyer, seller, listing và đồng ý kết nối. Dùng lại bridge đã có.
- [ ] Pending viewing proposal giữ listing, giờ có timezone, địa điểm và xác nhận của từng bên.
- [ ] Booking chỉ thực hiện với đề xuất đã được xác nhận đầy đủ và điều kiện demo đã thỏa.
- [ ] Dùng khóa định danh ổn định cho proposal/booking. Retry cùng đề xuất trả lại kết quả đã tạo.
- [ ] Tool thất bại hoặc timeout để lại trạng thái chính xác và phản hồi tương ứng.
- [ ] Chạy happy path tự tạo từ search đến booking.

**Hoàn thành khi** happy path có channel_id và booking_id thật trong mock storage. Gửi lại confirmation tạo một booking hiệu lực.

### Bước 4 — Objections, memory và feedback, khoảng 1,5–2 giờ

- [ ] c1 giữ riêng buyer cap và seller ask, xử lý khoảng cách giá bằng clarification hoặc phương án khác.
- [ ] c2 giữ nguồn thông tin giấy tờ, hỏi điều có ảnh hưởng đến lựa chọn và tạo HANDOFF chờ review có bằng chứng khi cần.
- [ ] Áp dụng policy demo đã ghi trong README cho listing cần review. Lựa chọn khác tiếp tục được tìm kiếm.
- [ ] c3 làm rõ mong muốn liên hệ trực tiếp và tôn trọng từ chối channel.
- [ ] Cập nhật rolling summary khi vượt cửa sổ recent messages, giữ raw messages để audit và facts quan trọng trong state.
- [ ] Tạo input feedback đơn giản gắn với turn, lưu correction và outcome được báo về nếu có.

**Hoàn thành khi** ba objection có trace giải thích được, thông tin vẫn đúng sau compaction và feedback truy được về context/state/action.

### Bước 5 — Evaluation và một vòng cải thiện, khoảng 2 giờ

- [ ] Script replay gọi cùng graph với UI. Mỗi run/case dùng storage và thread độc lập.
- [ ] Đánh giá tám prefix từ log gốc. Mỗi lần chỉ cho agent thấy lịch sử đến checkpoint và đánh giá quyết định tiếp theo.
- [ ] Historical agent messages dùng làm context. Tool thành công và consent được kiểm tra bằng bằng chứng tương ứng.
- [ ] Chạy happy path cùng các kiểm tra duplicate booking, tool failure, đổi constraint và summary compaction.
- [ ] Report số đếm state correctness, allowed-action correctness và lỗi tham số/commitment. Xuất trace cho các ví dụ cần phân tích.
- [ ] Chọn một lỗi quan sát được hoặc feedback cụ thể, sửa prompt/logic rồi chạy lại cùng suite.
- [ ] Viết phân tích 5–10 checkpoint với expected/actual, nguyên nhân và cách sửa. Ghi nhận cả trường hợp không cải thiện.

**Hoàn thành khi** có report tái chạy được và một vòng feedback-to-change được ghi lại. Lỗi còn tồn tại phải có mô tả và tác động cụ thể.

### Bước 6 — Bàn giao và rehearsal, khoảng 1–1,5 giờ

- [ ] README có problem statement, hypothesis, scope, architecture, assumptions, memory strategy, tool policy, cách chạy và failure modes.
- [ ] Xuất state schema và năm tool schemas từ definitions trong code.
- [ ] Đóng gói source, source JSONL, metadata bổ sung, seeded listings và eval cases. Configuration dùng giá trị mẫu.
- [ ] Ghi model và phiên bản prompt đã dùng trong evaluation report.
- [ ] Cài và chạy từ môi trường sạch, thử import/replay và smoke test UI.
- [ ] Chuẩn bị demo 5 phút với c1, một exception, happy path booking và kết quả evaluation.

**Hoàn thành khi** reviewer có thể cài, chạy chat, replay và đọc kết quả theo README.

## 5. Cấu trúc repo dự kiến

| Đường dẫn | Trách nhiệm |
|---|---|
| app.py | Streamlit UI và feedback input |
| marketplace/graph.py | Bốn node, routing và giới hạn lượt |
| marketplace/schemas.py | Input, state và tool contracts |
| marketplace/tools.py | Năm hàm mock, validation và deduplication |
| marketplace/storage.py | Messages, events, bridge và booking records, checkpoint setup |
| marketplace/prompts.py | Instructions extraction, agent và summary |
| data/ | Original JSONL, metadata, listings và synthetic conversations |
| eval/run.py | Chạy checkpoint và technical regression qua cùng graph |
| eval/cases.jsonl | Expected state fields và allowed actions |
| eval/report.md | Kết quả thực tế và error analysis |
| schemas/ | State/tool JSON schemas được xuất từ code |
| docs/decision-log.md | Các quyết định, giả định, bằng chứng và thay đổi |
| README.md | Hướng dẫn và giải thích hệ thống |

Tên file là kế hoạch tổ chức, có thể gộp nếu một module quá nhỏ. Core graph chạy được độc lập với UI.

## 6. Tiêu chí nghiệm thu

- [ ] Có lượt gọi model thật hiểu input và tự chọn tool trong các case phù hợp.
- [ ] Cả buyer và seller gửi được tin trong demo, phản hồi có đúng audience.
- [ ] Năm tool có schema và hành vi chạy được. Mỗi completed action có tool result và bản ghi.
- [ ] Lead tiếp tục đúng sau khi khởi động lại. Facts có nguồn, summary giữ bối cảnh và raw logs có thể kiểm tra lại.
- [ ] Ràng buộc và xác nhận gắn đúng listing/proposal. Duplicate và failure không tạo commitment sai.
- [ ] Có handoff local chờ xử lý được ghi rõ là mô phỏng.
- [ ] Có metrics, phân tích 5–10 ví dụ và một vòng thay đổi dựa trên lỗi/feedback.
- [ ] Có đủ artifacts và một lần clean-run được ghi nhận.

## 7. Điều chỉnh khi thiếu thời gian hoặc gặp blocker

Ưu tiên lần lượt core chat/state/search, bridge/booking, ba sample objections, memory, evaluation và tài liệu. Giữ UI ở mức chat và vùng debug nhỏ.

Các phần có thể giản lược gồm trang trí listing, streaming, dashboard bổ sung, benchmark baseline, export tiện ích và deployment. Một report Markdown cùng trace là đủ cho evaluation. Handoff dùng sự kiện local chờ xử lý.

Nếu quyền truy cập model hoặc network bị chặn, tiếp tục schema, fixtures, deterministic tool checks và replay infrastructure. Báo rõ phần live-model còn bị chặn. Ghi riêng kết quả kiểm tra tool và kết quả agent được đo thực tế.

## 8. Bằng chứng giữ lại cho presentation

| Mốc | Bằng chứng | Điều giải thích được |
|---|---|---|
| Sau bước 1 | Tám annotated checkpoints và working assumptions | Đọc đề mơ hồ rồi chuyển thành điều kiện kiểm chứng |
| Sau bước 2 | State trước/sau khi buyer sửa ngân sách, search trace | Product judgment được chuyển thành dữ liệu và hành động |
| Sau bước 3 | Booking record, confirmation và duplicate result | Agent có thể thực hiện hành động nhất quán |
| Sau bước 4 | Một HANDOFF hoặc channel refusal được xử lý | Khi nào nên hỏi, tiếp tục hoặc chuyển người phụ trách |
| Sau bước 5 | Lỗi quan sát được, thay đổi và kết quả chạy lại | Cách cải thiện dựa trên dữ liệu |

Mỗi decision entry ghi câu hỏi, lựa chọn, lý do, evidence và cách kiểm chứng. Phần kết quả chỉ điền sau khi chạy.

## 9. Tài liệu tham chiếu

- [Đề bài và dữ liệu gốc](https://aiproductengineer.notion.site/)
- [Decision log đã lưu](https://chatgpt.com/library?file_id=libfile_69c3a0691af48191b409c12994a132e8&account_id=personal)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

**Ghi chú phạm vi** — Plan này dùng lựa chọn LangGraph mới nhất trong cuộc thảo luận và cụ thể hóa scope nhỏ đã thống nhất. Khoảng 10–13 giờ làm việc tập trung và khoảng đệm 1,5–2 giờ là ước lượng ban đầu, cần cập nhật theo tiến độ thực tế.

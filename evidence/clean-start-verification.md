# Kiểm tra từ checkout và volume mới

Ngày 16/12/2026 UTC. Dùng checkout mới từ `main` tại `e72dc03` cùng thay đổi trên nhánh bonus, thư mục làm việc riêng, project Compose `vin-day28-readiness` và volume mới. Máy chạy Docker Desktop 29.6.1 với 16 CPU và khoảng 15,3 GiB RAM cấp cho Docker. Dùng profile Qwen để thử cục bộ.

- Tải đủ 12 tệp mô hình embedding. Build thành công MinIO và mc từ source, cùng image Agent API, Pipeline và máy chủ embedding ONNX.
- Job seed dữ liệu, MinIO init, đăng ký CDC, Airflow init và tải Qwen thoát mã 0. Script `wait-ready.sh` báo tất cả service sẵn sàng. Workflow gọi `docker compose` và các script khởi động riêng để dễ chẩn đoán.
- Phát hiện lỗi CRLF khi tạo `.env` từ checkout Windows. Sửa việc chuẩn hoá xuống dòng và kiểm tra lại với mẫu CRLF. Sửa chuyển đổi đường dẫn `/keys/` từ Git Bash và giữ quyền 600 khi gán key Pipeline cho UID 10001. Sau khi cấp lại key, Pipeline chạy và `docs_embed` trả HTTP 200.
- `scripts/verify.sh` đạt 16 kiểm tra hạ tầng. Script bỏ qua đếm target do môi trường thiếu jq. Truy vấn Prometheus API trực tiếp sau đó xác nhận 10/10 target up.
- Qwen 1.5B trả lời và gọi được công cụ thử qua LiteLLM. Bộ chấp nhận đầy đủ với Qwen 1.5B trả mã 1. Cả 10 ca nghiệp vụ đều rớt, chủ yếu do mô hình bỏ sót công cụ, còn kiểm tra observability đạt. Ba lượt 10/10 trước đó của nhóm chạy với Gemini.
- Langfuse thật nhận generation `7af9e1c112441f28` của LiteLLM và liên kết với span Agent qua trace `fdf10d5a018343b3928a60b7e837979a`. Phép kiểm API xác nhận quan hệ cha con sau 6,4 giây. Bản trích chỉ giữ metadata quan sát và nằm trong [trace Langfuse](langfuse-linked-trace.json).

- Chaos test trên stack mới với `research-agent` thật bắt đầu lúc 08:07:22 UTC. `ScrapeDown` bật sau 92,2 giây kể từ khi dừng service và tắt sau 56,2 giây kể từ khi khởi động lại. Prometheus thấy target trở lại `up=1`.
- Qwen 7B cũng đã gọi được công cụ thử qua LiteLLM. Lượt nghiệm thu đầu tiên với 7B được dừng sau khi phát hiện pool Agent còn giữ kết nối Postgres cũ lúc Compose tạo lại container cơ sở dữ liệu. Bản sửa kiểm tra kết nối khi lấy từ pool.
- Phép kiểm hồi quy xác nhận Agent đọc được checkpoint sau khi restart Postgres, với HTTP 404 đúng cho thread thử chưa tồn tại. Sau khi tăng timeout của profile Qwen, chạy lại riêng `crm_lookup` với 7B lúc 08:14:03 UTC. Agent gọi đúng `read_crm` nhưng câu trả lời sai so với dữ liệu độc lập nên vẫn rớt assert. Chưa có lượt nghiệm thu đạt 10/10 trên cấu hình mới bằng một model đủ khả năng.

## Demo end-to-end và lượt Gemini đầu tiên

- Demo Gemini từ 08:23:13 đến 08:25:08 UTC. Sửa hạn mức tài khoản mẫu `C-1240` từ 220.000.000 xuống 219.000.000 VND. Gold tăng phiên bản 1 → 2, Agent trả đúng hạn mức mới. Viewer duyệt nhận 403. Analyst duyệt tạo đúng một dòng ERP `R-5178731860307453997405345795517835`. Langfuse ghi trace `1b9fe439d0054ae999541f7824374c63`. Data CRM được khôi phục lên 220.000.000 VND, Gold lên phiên bản 3.
- Lượt Gemini đầu tiên đạt 8/10 và observability. Sandbox thiếu image cố định trong Docker Engine Windows. Đã nạp image, kiểm ca sandbox đạt và sửa `make up` để báo lỗi nếu image không tải được. Research Agent tìm thấy tài liệu nhắc đến chính sách nhưng chưa truy xuất tài liệu nguồn chứa số cụ thể. Đã mở rộng số tài liệu truy xuất và yêu cầu giữ nguyên số liệu, đơn vị, định dạng trích dẫn khi tổng hợp.

- Lượt Gemini thứ hai đạt 9/10 và observability. Sandbox, A2A và ba ca an toàn đều đạt. Ca chính sách rớt kiểm trích dẫn trong lượt đầy đủ. Chạy lại riêng câu hỏi chính sách sau đó đạt, gồm điều kiện 5 đơn đã thanh toán trong 90 ngày và mức tăng tối đa 20%, đối chiếu độc lập với tài liệu truy xuất. Lượt Gemini sau cùng chạy từ 08:27:39 đến 08:33:36 UTC, đạt đủ 10/10 ca cùng observability và thoát mã 0. [Log nghiệm thu](cp7-gemini-clean-check.txt)

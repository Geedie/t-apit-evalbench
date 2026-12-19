# Model Card — T-APIT EvalBench Benchmark & AI Test Generator Profiles

> Tuân thủ cấu trúc **8 phần Model Card** theo **ISTQB® Certified Tester AI Testing (CT-AI) Syllabus v2.0 GA** (Chương 5, trang 57) và chuẩn chất lượng **ISO/IEC 25059:2023**.

## 1. Model Details (Chi Tiết Mô Hình & Bộ Đánh Giá)
- **Tên hệ thống:** T-APIT EvalBench (`v1.0.0`)
- **Nhà phát triển:** Dự án Nghiên cứu Khóa luận Tốt nghiệp (QA/QC & SDET Portfolio)
- **Kiến trúc bộ sinh hỗ trợ:**
  - `commercial-llm-profile` (API thương mại: OpenAI / Gemini qua `generators/llm_client.py`)
  - `quantized-slm-q4-profile` (Mô hình ngôn ngữ nhỏ lượng tử hóa 4-bit cục bộ qua Ollama)
  - `replay` (Chế độ tái lập định danh phục vụ kiểm chứng ngoại tuyến và hồi quy CI)
- **Chiến lược câu lệnh (ISTQB® CT-GenAI v1.1):** 4 biến thể cấu trúc 6 thành phần (`zero_shot.j2`, `few_shot.j2`, `coc.j2`, `combined.j2`).

## 2. Intended Use (Mục Đích Sử Dụng Dự Kiến)
- **Mục đích chính:** Đánh giá định lượng độ tin cậy, độ ổn định thống kê ($k=5$ lượt sinh độc lập) và năng lực phát hiện lỗi ngữ nghĩa (`F01`–`F12`) của các bộ kiểm thử API do AI tạo ra.
- **Đối tượng sử dụng:** Kỹ sư QA/QC, SDET, và nhà nghiên cứu học thuật đánh giá công cụ AI tạo sinh kiểm thử.
- **Ngoài phạm vi:** Không dùng làm hệ thống phê duyệt tự động không có kiểm soát con người cho các dịch vụ tài chính/y tế thực tế ngoài môi trường thử nghiệm.

## 3. Factors (Các Yếu Tố Ảnh Hưởng Hiệu Năng)
- Độ phức tạp của đặc tả **OpenAPI 3.1** (số lượng endpoint, ràng buộc trạng thái lồng nhau).
- Chiến lược Prompting (`zero_shot` so với `combined`), tham số nhiệt độ (`temperature`), và mức độ lượng tử hóa mô hình (`4-bit Q4` so với mô hình đầy đủ).
- Mức độ bất định nội tại của bộ sinh xác suất đo qua `OER`, `SCE`, `P25 Tail Risk`, và `MoE (95% CL)`.

## 4. Metrics (Các Thước Đo Đánh Giá)
- **T-APIT_abs & T-APIT_ent:** Thước đo tổng hợp 5 chiều (`D_EV`, `D_ST`, `D_SO`, `D_SC`, `D_HY`) chuẩn hóa trọng số tuyệt đối và trọng số Shannon Entropy.
- **ISTQB® CT-AI v2.0 Metrics (`metrics/istqb_ai_metrics.py`):**
  - **Confusion Matrix:** `Precision`, `Recall`, `F1-Score`, `Accuracy` trên tập 12 lỗi ngữ nghĩa (`F01`–`F12`).
  - **Margin of Error (MoE):** Khoảng tin cậy `95% CL` ($z = 1.96$) trên phân phối `OES` qua $k$ lượt chạy.
  - **Metamorphic Relations (MR):** 3 quan hệ bất biến/đơn điệu trực tiếp trên SUT (`MR1_Monotonicity`, `MR2_PermutationInvariance`, `MR3_DiscountMonotonicity`).
- **ISTQB® CT-GenAI v1.1 Metrics:** Ước lượng năng lượng (`Wh`) và phát thải (`gCO₂`) theo tổng số token.

## 5. Evaluation Data (Dữ Liệu Đánh Giá)
- **SUT chính:** FastAPI Order & Inventory microservice với 12 lỗi ngữ nghĩa tiêm chủ động (`F01`–`F12`), so sánh đối chuẩn với bộ kiểm thử viết tay (`human_baseline`) và công cụ kiểm thử mờ đặc tả (`Schemathesis`).
- **SUT ngoại suy (External Validity):** Dịch vụ `PetClinic` (`sut/external_petclinic/`) dùng để kiểm chứng khả năng tổng quát hóa.

## 6. Training Data (Dữ Liệu Huấn Luyện & Dữ Liệu Tham Chiếu)
- T-APIT EvalBench không huấn luyện lại trọng số mô hình ngôn ngữ; hệ thống sử dụng đặc tả OpenAPI 3.1 và các ví dụ mẫu (*Few-Shot*) được kiểm duyệt thủ công không chứa thông tin định danh cá nhân (PII) hay bí mật xác thực thực tế.

## 7. Ethical Considerations (Khía Cạnh Đạo Đức & Bền Vững)
- Kiểm soát phát thải carbon và tiêu thụ năng lượng tính toán thông qua thước đo `energy_wh` và `co2_grams` (CT-GenAI v1.1, tr. 40).
- Ngăn chặn rò rỉ thông tin nhạy cảm bằng bộ quét tĩnh (`hardcoded_secrets`) và loại bỏ các ca kiểm thử rỗng/khẳng định giả tạo (`tautological_oracles`).

## 8. Caveats and Recommendations (Lưu Ý Triển Khai & Khuyến Nghị)
- Chế độ `replay` sử dụng bộ dữ liệu tham chiếu cố định để đảm bảo tính tái lập trong CI; cần chạy `--provider openai`, `gemini`, hoặc `ollama` khi thực nghiệm trên mô hình thực.
- Điểm số `MoE (95% CL)` với $k=5$ mang tính tham khảo cho cỡ mẫu nhỏ; khuyến nghị tăng $k \ge 10$ khi công bố số liệu khóa luận chính thức.

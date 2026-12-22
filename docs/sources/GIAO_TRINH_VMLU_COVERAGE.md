# Độ phủ 58 môn (danh mục VMLU) của hai nguồn giáo trình, phần còn thiếu và kế hoạch bổ sung

Ngày kiểm: 2026-12-11. Người yêu cầu: chủ dự án ("kiểm tra luôn cả nguồn giao_trinh, sau đó viết file md báo cáo chi tiết những phần còn thiếu và kế hoạch chi tiết để bổ sung thêm những nguồn đó, và cả những nguồn nào còn yếu").

Danh sách 58 môn chủ dự án đưa ra trùng với 58 môn của bộ đánh giá **VMLU** (`ZaloAI/VMLU`). Báo cáo này đo xem kho giáo trình hiện có phủ các môn đó tới đâu, để bổ sung tài liệu **học** (giáo trình, sách, văn bản gốc) cho môn còn thiếu. Xem lưu ý về nhiễm benchmark ở mục 5.

## 0. Tóm tắt

| Mức | Số môn | Môn |
|---|---|---|
| **Đủ** (≥ 2 giáo trình tiếng Việt dạng sách, ≥ ~1.500 trang) | 15 | 15, 19, 21, 27, 30, 31, 35*, 43, 46, 47, 48, 52, 53, 28/29 (gộp), 49 (phần ngôn ngữ) |
| **Yếu** (có nhưng mỏng, chủ yếu slide, hoặc phần lớn tiếng Anh) | 14 | 11, 12, 13, 14, 16, 17, 18, 20, 26, 36*, 39, 40, 45, 50 |
| **Thiếu hẳn** | 29 | 1–10, 22–25, 32–34, 37, 38, 41, 42, 44, 51, 54, 55, 56, 57, 58 |

(*) 35 High School History và 36 High School Literature chỉ có tài liệu bậc đại học / học thuật, không phải chương trình phổ thông.

Hai kết luận chính:
1. **Toàn bộ khối phổ thông (17 môn: 1–10, 22–25, 32–34, 36) không có tài liệu nào** trong cả hai nguồn. Đây là lỗ lớn nhất; nguồn đúng là SGK, nhưng SGK có bản quyền NXB Giáo dục (Nhóm C trong `docs/sources/SOURCE_CANDIDATES.md`).
2. **Khối nghề nghiệp / chuyên ngành** (luật chuyên ngành, kế toán, thuế, công chức, dược lâm sàng, mầm non, bằng lái: 37–42, 44, 50, 51, 54–58) gần như trống. Nhiều môn trong đó lại **lấp được một phần ngay bằng nguồn văn bản pháp luật đã tải** (`vbpl` ~174.000 văn bản có tiêu đề, `phap_luat`, `anle`) mà không cần crawl mới.

## 1. Hai nguồn được kiểm

| Nguồn | Thư mục | File | Ghi chú |
|---|---|---|---|
| `giao_trinh` (gốc) | `data/raw/giao_trinh/` (14 ngành) | 1.687 | Text + OCR xong (GT-09, GT-16). Nghiêng hẳn về kỹ thuật: Kỹ thuật điện 624 file, Điện – Điện tử 356, CNTT 288. **Nhiều slide** (≤ 800 ký tự / trang) và **nhiều tài liệu tiếng Anh** (Logistic, Du lịch, Tiếng Anh KHKT 0% tiếng Việt; Hóa học 17%; Nguyên lý hệ điều hành 9%). |
| `giao_trinh_bo_sung_v1` | `data/raw/giao_trinh_bo_sung_v1/` (30 thư mục) | 496 | Drive "Tài liệu đại cương", khối xã hội – nhân văn. Đang OCR GPU (GB-11..GB-14): còn ~59.000 trang chờ OCR, nên "trang" ở dưới gồm cả trang chưa có chữ. Thư mục "27. Địa lý du lịch" rỗng. |

Cách đo: duyệt checkpoint `interim/giao_trinh_text/*.json` của từng nguồn. Ghép vào môn theo tên thư mục / tên file, mở trang đầu khi tên không rõ. Đếm số trang, số ký tự và tỷ lệ tiếng Việt: chữ có dấu tiếng Việt trong 200k ký tự đầu, ≥ 10% thì tính là file tiếng Việt. "Slide" là trang có dưới 800 ký tự. Đây là ước lượng; các file tên kiểu "view - 2021-…" được tính theo thư mục chứa chúng. Bảng chi tiết từng file nằm ở thư mục scratch của phiên làm việc, không lưu vào repo.

## 2. Bảng chi tiết 58 môn

Ký hiệu nguồn: **G** = giao_trinh gốc, **B** = giao_trinh_bo_sung_v1. "tr." = trang, "Mc" = triệu ký tự đã trích (chỉ có ở G vì B còn chờ OCR).

### 2.1 STEM (1–21)

| # | Môn | Mức | Đang có | Còn thiếu / cần tìm |
|---|---|---|---|---|
| 1 | Elementary Mathematics | Thiếu | Không có | SGK Toán 1–5 |
| 2 | Elementary Science | Thiếu | Không có | SGK Tự nhiên và Xã hội 1–3, Khoa học 4–5 |
| 3 | Middle School Biology | Thiếu | Không có | SGK Khoa học tự nhiên 6–9 (phần Sinh) |
| 4 | Middle School Chemistry | Thiếu | Không có | SGK KHTN 6–9 (phần Hoá) |
| 5 | Middle School Mathematics | Thiếu | Không có | SGK Toán 6–9 |
| 6 | Middle School Physics | Thiếu | Không có | SGK KHTN 6–9 (phần Lý) |
| 7 | High School Biology | Thiếu | Gần: G "Sinh học – Bộ Y tế" (205 tr., bậc đại học y) | SGK Sinh 10–12 |
| 8 | High School Chemistry | Thiếu | Không có (G "Hóa học" là hoá tính toán bậc cao, 83% tiếng Anh) | SGK Hoá 10–12 |
| 9 | High School Mathematics | Thiếu | Gần: G Giải tích 1–3, Đại số tuyến tính (bậc đại học, ~610 tr.) | SGK Toán 10–12 |
| 10 | High School Physics | Thiếu | Gần: G Vật lý đại cương 1–3 (slide) | SGK Vật lý 10–12 |
| 11 | Applied Informatics | Yếu | G: CNTT (Web, di động, đa nền tảng, khoa học dữ liệu, trực quan hoá, PTTK hệ thống, CSDL; phần lớn slide); B: Tin học đại cương (258 tr.), Excel, SPSS, GIS | Giáo trình Tin học ứng dụng / Tin học văn phòng dạng sách tiếng Việt |
| 12 | Computer Architecture | Yếu → vừa | G: Kiến trúc máy tính (8 file, 527 tr., slide); Vi xử lý và kiến trúc máy tính (1.572 tr., 1,53 Mc); Kỹ thuật vi xử lý (1.432 tr., 30% tiếng Việt) | 1–2 giáo trình kiến trúc máy tính tiếng Việt dạng sách |
| 13 | Computer Network | Yếu | G: Mạng máy tính và IoT (996 tr., slide), Lập trình mạng, Thiết kế triển khai mạng IP, Phòng chống tấn công mạng, Nhập môn ATTT, Cơ sở mạng thông tin (21% tiếng Việt); tổng ~3.200 tr. / ~2,8 Mc, chủ yếu slide | Giáo trình Mạng máy tính tiếng Việt dạng sách |
| 14 | Discrete Mathematics | Yếu | G: Toán rời rạc 11 file, 1.013 tr., 0,38 Mc, **toàn slide** | Giáo trình Toán rời rạc dạng sách |
| 15 | Electrical Engineering | **Đủ** | G: Kỹ thuật điện (624 file: mạch tuyến tính, hệ thống điện, cao áp, trường điện từ, truyền động…) + Điện – Điện tử (356 file); ~50% tiếng Việt | Không cấp thiết |
| 16 | Introduction to Chemistry | Yếu | G: Hóa học 5 file (2 file tiếng Việt, nâng cao), Hóa sinh Y HN (452 tr.); B: hoá kỹ thuật môi trường (~410 tr.) | Giáo trình Hoá đại cương / Hoá học đại cương |
| 17 | Introduction to Physics | Yếu | G: Vật lý đại cương 1–3 (26 file, 604 tr., 0,18 Mc, **toàn slide**); Lý sinh Y HN (447 tr.) | Giáo trình Vật lý đại cương dạng sách (tập 1–3) |
| 18 | Introduction to Programming | Yếu → vừa | G: Kỹ thuật lập trình (CNTT 9 file + KTĐ 23 file, 41% tiếng Việt), OOP, CTDL&GT, CTDL và thuật toán; ~3.900 tr. / ~1,6 Mc, phần lớn slide | Giáo trình Nhập môn lập trình / Kỹ thuật lập trình C/Python tiếng Việt dạng sách |
| 19 | Metrology Engineer | **Đủ** | G: Kỹ thuật đo lường (31 file, 2.594 tr.), Hệ thống đo và điều khiển công nghiệp (3.351 tr.), Đo lường điện tử, Đo lường tự động | Đo lường pháp định / văn bản đo lường (Luật Đo lường 2011, ĐLVN) ở `vbpl` |
| 20 | Operating System | Yếu (tiếng Việt) | G: Nguyên lý hệ điều hành 7 file, 3.051 tr., 5,15 Mc nhưng **chỉ 9% tiếng Việt** | Giáo trình Hệ điều hành tiếng Việt |
| 21 | Statistics and Probability | **Đủ** | G: Xác suất thống kê (18 file, slide), Thống kê ứng dụng và thực nghiệm, Kinh tế lượng; B: Thống kê ứng dụng KT-XH (537 tr.), Maths for Social Sciences, SPSS 1–5 | Không cấp thiết |

### 2.2 Social science (22–31)

| # | Môn | Mức | Đang có | Còn thiếu / cần tìm |
|---|---|---|---|---|
| 22 | Middle School Civil Education | Thiếu | Không có | SGK GDCD 6–9 |
| 23 | Middle School Geography | Thiếu | Không có | SGK Lịch sử và Địa lý 6–9 (phần Địa) |
| 24 | High School Civil Education | Thiếu | Không có | SGK GDCD / Giáo dục kinh tế và pháp luật 10–12 |
| 25 | High School Geography | Thiếu | Không có (B "Địa lý du lịch" rỗng; G "Viễn thám và GIS" không phải địa lý phổ thông) | SGK Địa lý 10–12, Địa lý Việt Nam |
| 26 | Business Administration | Yếu (tiếng Việt) | G: Logistic 61 file ~11.200 tr. nhưng **100% tiếng Anh**; Quản trị sản xuất, Kinh tế và quản lý công nghiệp (slide); B: nghiệp vụ thư ký (7), PR (9), tổ chức sự kiện (2), tâm lý học quản lý | Giáo trình Quản trị học, Quản trị kinh doanh, Marketing căn bản tiếng Việt |
| 27 | Ho Chi Minh Ideology | **Đủ** | B: 15 file (~2.180 tr.); G: Giáo trình TTHCM (136 tr.); nguồn khác: `stbook/chu-tich-ho-chi-minh` (147 sách) | Không cấp thiết |
| 28 | Macroeconomics | Đủ (gộp) | B: Kinh tế học đại cương (4 sách: SPKT, Nguyễn Văn Luân, Samuelson tập 1–2; 1.712 tr.); G: Toán kinh tế, Kinh tế quốc tế (slide) | Nên thêm giáo trình Kinh tế vĩ mô riêng (NEU…) |
| 29 | Microeconomics | Đủ (gộp) | Như 28 (Samuelson tập 1 phần vi mô) | Nên thêm giáo trình Kinh tế vi mô riêng |
| 30 | Principles of Marxism and Leninism | **Đủ** | B: 38 file (~5.950 tr.); G: Lý luận chính trị (Triết, KTCT, GTTHMLN); `stbook/kinh-dien` (114 sách) | Không cấp thiết |
| 31 | Sociology | **Đủ** | B: Xã hội học đại cương 12 file + Nhân học (~4.380 tr.) | Không cấp thiết |

### 2.3 Humanity (32–49)

| # | Môn | Mức | Đang có | Còn thiếu / cần tìm |
|---|---|---|---|---|
| 32 | Elementary History | Thiếu | Không có | SGK Lịch sử và Địa lý 4–5 |
| 33 | Middle School History | Thiếu | Không có | SGK Lịch sử và Địa lý 6–9 (phần Sử) |
| 34 | Middle School Literature | Thiếu | Không có | SGK Ngữ văn 6–9, tác phẩm trong chương trình |
| 35 | High School History | Gần, nội dung đủ | G: **Lịch sử Việt Nam trọn bộ 15 tập** (9.123 tr., 15,95 Mc, 100% tiếng Việt); B: Tiến trình lịch sử Việt Nam, Đại cương LSVN (9 sách ~3.400 tr.) | SGK Lịch sử 10–12 (cách trình bày phổ thông, lịch sử thế giới cận – hiện đại) |
| 36 | High School Literature | Yếu | B: 1 giáo trình lý luận văn học (223 tr.) | SGK Ngữ văn 10–12, văn học sử Việt Nam, tác phẩm văn học (bản quyền hết hạn) |
| 37 | Administrative Law | Thiếu (giáo trình) | B: vài luật / nghị định về bộ máy và xử phạt hành chính | Giáo trình Luật hành chính; văn bản: Luật Xử lý vi phạm hành chính, Luật Tổ chức Chính phủ… (`vbpl`) |
| 38 | Business Law | Thiếu | Không có | Giáo trình Luật kinh doanh / thương mại; Luật Doanh nghiệp, Luật Thương mại, Luật Đầu tư (`vbpl`) |
| 39 | Civil Law | Yếu | B: văn bản Bộ luật Dân sự 2015 (.doc) | Giáo trình Luật dân sự; án lệ dân sự (`anle`) |
| 40 | Criminal Law | Yếu | B: Bộ luật Hình sự 2015, luật sửa đổi 2017 và 2025, Tâm lý học pháp lý | Giáo trình Luật hình sự; án lệ hình sự (`anle`) |
| 41 | Economic Law | Thiếu | B: chỉ Bộ luật Lao động 2019 | Giáo trình Luật kinh tế; Luật Cạnh tranh, Luật Phá sản… (`vbpl`) |
| 42 | Education Law | Thiếu | Không có | Luật Giáo dục 2019, Luật Giáo dục đại học, Điều lệ trường (`vbpl`) |
| 43 | History of World Civilization | **Đủ** | B: 27 file (~7.050 tr.; Vũ Dương Ninh, lịch sử thế giới cổ / trung / cận đại, Đông Nam Á, Ấn Độ, Trung Quốc) | Không cấp thiết |
| 44 | Ideological and Moral Cultivation | Thiếu | Không có (gần: B "Pháp luật và đạo đức báo chí") | Giáo trình Đạo đức học, Giáo dục công dân; sách đạo đức Hồ Chí Minh (`stbook`) |
| 45 | Introduction to Laws | Yếu → vừa | B: Pháp luật đại cương 13 file (giáo trình ĐH KHXH&NV 2018 280 tr., Hiến pháp 2013, Hiến pháp các nước, Công pháp quốc tế); G: giáo trình PLĐC ĐHSP TP.HCM (155 tr.) | Thêm 1–2 giáo trình Lý luận nhà nước và pháp luật |
| 46 | Introduction to Vietnam Culture | **Đủ** (sau OCR) | B: 23 file (~4.980 tr.; Trần Ngọc Thêm, Trần Quốc Vượng, Chu Xuân Diên…), gần hết còn chờ OCR | Không cấp thiết |
| 47 | Logic | **Đủ** | B: 15 file (~3.770 tr.) | Không cấp thiết |
| 48 | Revolutionary Policy of the Vietnamese Communist Party | **Đủ** | B: 11 file (~2.670 tr.); G: Giáo trình LSĐCSVN (224 tr.); `stbook/van-kien-dang` (42), `tulieuvankien` (14.188 mục) | Không cấp thiết |
| 49 | Vietnamese Language and Literature | Vừa (ngôn ngữ) / yếu (văn học) | B: Dẫn luận ngôn ngữ học (9), Thực hành văn bản tiếng Việt (4), Ngôn ngữ báo chí, Logic và tiếng Việt (~4.640 tr.) | Giáo trình Tiếng Việt thực hành, Văn học Việt Nam (văn học sử) |

### 2.4 Others (50–58)

| # | Môn | Mức | Đang có | Còn thiếu / cần tìm |
|---|---|---|---|---|
| 50 | Accountant | Yếu | B: 1 sách "nghiệp vụ thư ký – hành chính – quản trị – kế toán" (207 tr.) | Giáo trình Nguyên lý kế toán, Kế toán tài chính; Luật Kế toán, chuẩn mực kế toán VAS, Thông tư 200/2014, 133/2016 (`vbpl`) |
| 51 | Clinical Pharmacology | Thiếu | G "Giáo trình y học" (18 sách) **không có dược lý** | Giáo trình Dược lý học, Dược lâm sàng; Dược thư quốc gia (cần kiểm quyền) |
| 52 | Environmental Engineering | **Đủ** | B: Kỹ thuật môi trường 119 file + Môi trường và phát triển (~8.000 tr.); G: Độc học môi trường | Không cấp thiết |
| 53 | Internal Basic Medicine | **Đủ** | G: Bệnh học nội khoa tập 1–2 (Y HN 2020), Triệu chứng học nội khoa 1–2, Sinh lý học, Guyton (tiếng Việt), Hóa sinh, Lý sinh (18 sách, 8.444 tr., 17,3 Mc, 100% tiếng Việt) | Không cấp thiết |
| 54 | Preschool Pedagogy | Thiếu | Gần: B tâm lý học giáo dục / dạy học / phát triển (7 sách ~2.000 tr.) | Giáo trình Giáo dục học mầm non, Tâm lý học trẻ em; Chương trình GD mầm non (Thông tư 51/2020, `vbpl`) |
| 55 | Tax Accountant | Thiếu | Không có | Giáo trình Thuế, Kế toán thuế; Luật Quản lý thuế 2019, Luật Thuế TNDN / GTGT / TNCN và thông tư hướng dẫn (`vbpl`) |
| 56 | Tax Civil Servant | Thiếu | Không có | Như 55 + Luật Cán bộ, công chức |
| 57 | Civil Servant | Thiếu (gần) | B: Nghị định 30/2020 (văn thư), thể thức văn bản, nghiệp vụ hành chính văn phòng (~230 tr.) | Luật Cán bộ, công chức; Luật Viên chức; Luật Tổ chức chính quyền địa phương; tài liệu bồi dưỡng quản lý nhà nước (`vbpl`, `stbook/xay-dung-dang-nha-nuoc`) |
| 58 | Driving License Certificate | Thiếu | Không có | Luật Trật tự, an toàn giao thông đường bộ 2024, Luật Đường bộ 2024, nghị định xử phạt (`vbpl`); QCVN 41:2024/BGTVT (báo hiệu đường bộ) **không có** trong `vbpl`, phải tìm nguồn riêng (cổng Bộ Xây dựng / Cục Đường bộ, kiểm quyền) |

## 3. Môn đã có nhưng còn yếu: cần tìm thêm tài liệu

Xếp theo mức ưu tiên (nặng trước):

| Môn | Điểm yếu | Cần tìm |
|---|---|---|
| 20 Operating System | 91% nội dung là tiếng Anh | ≥ 1 giáo trình Hệ điều hành tiếng Việt (vd. bài giảng của các trường kỹ thuật) |
| 14 Discrete Mathematics, 17 Introduction to Physics | Chỉ có slide (0,05–0,4 Mc) | Giáo trình dạng sách: Toán rời rạc; Vật lý đại cương tập 1–3 |
| 26 Business Administration | Phần lớn tiếng Anh (Logistic); tiếng Việt chỉ có slide / tài liệu nghiệp vụ | Quản trị học, Quản trị doanh nghiệp, Marketing căn bản, Quản trị nhân lực (tiếng Việt) |
| 16 Introduction to Chemistry | Không có hoá đại cương | Hoá học đại cương, Hoá vô cơ / hữu cơ cơ sở |
| 11, 13, 18 (Tin học ứng dụng, Mạng, Lập trình) | Nhiều file nhưng phần lớn slide | Mỗi môn 1–2 giáo trình dạng sách tiếng Việt |
| 12 Computer Architecture | Một nửa khối lượng là sách tiếng Anh / vi xử lý | 1 giáo trình Kiến trúc máy tính tiếng Việt |
| 28, 29 Macro / Microeconomics | 4 sách kinh tế học đại cương, không có giáo trình vi mô / vĩ mô riêng | Giáo trình Kinh tế vi mô, Kinh tế vĩ mô |
| 36, 49 (Văn học) | Gần như không có văn học | Văn học sử Việt Nam, tác phẩm văn học hết hạn bản quyền |
| 39, 40, 45 (Luật dân sự, hình sự, đại cương) | Chỉ có văn bản luật, 1–2 giáo trình | Giáo trình luật tương ứng, án lệ |
| 50 Accountant | 1 sách nghiệp vụ | Nguyên lý kế toán + văn bản kế toán |
| 46 Vietnam Culture, 43, 30, 27 | Đủ nhưng **phần lớn còn chờ OCR** | Không cần tìm thêm; chỉ cần chạy xong OCR GPU của B |

Lưu ý thêm về chất lượng nguồn G:
- Khoảng một nửa khối CNTT và Truyền thông số là slide. Ngoài ra, Truyền thông số có 5/8 môn **0% tiếng Việt**.
- Logistic, Du lịch và Tiếng Anh trong KHKT hoàn toàn tiếng Anh. Theo quyết định cũ thì vẫn giữ sách tiếng Anh, nhưng chúng không giúp các môn VMLU.

## 4. Kế hoạch bổ sung chi tiết

Nguyên tắc chung, giữ như các nguồn khác:
- Chỉ lấy nguồn hợp lệ: không né robots.txt, không đăng nhập, không bỏ kiểm chứng chỉ.
- Nguồn bản quyền chưa rõ thì vào quarantine.
- Mỗi lô mới đi qua đúng pipeline hiện có: trích text / OCR VLM, rồi pipeline chung (dedup với các nguồn đã có).

### Bước 1. Dùng ngay các nguồn đã tải (không crawl mới, rẻ nhất)

| Nhóm môn | Nguồn đã có | Việc cần làm | Ước lượng công |
|---|---|---|---|
| Luật: 37–42, 45 (văn bản), 55–58 (văn bản), 50 (văn bản kế toán), 54 (chương trình mầm non), 19 (Luật Đo lường) | `raw/vbpl` (~174.000 văn bản có tiêu đề; đã kiểm có: Luật Giáo dục 29 mục, Luật Doanh nghiệp 59, Luật Thương mại 43, Luật Quản lý thuế 37, Luật Kế toán 10, Thông tư 200/2014/TT-BTC 3, Luật Cán bộ, công chức 7, Luật Viên chức 3, Luật Trật tự, an toàn giao thông đường bộ 20, Luật Đường bộ 3, Luật Đo lường 3, Thông tư 32/2018/TT-BGDĐT (chương trình GDPT) 4, Thông tư 51/2020/TT-BGDĐT (mầm non) 1, văn bản về xử lý vi phạm hành chính 277; số mục gồm cả văn bản sửa đổi / hướng dẫn nhắc tới luật đó), `raw/phap_luat`, `raw/anle` | (a) Viết bộ lọc theo **lĩnh vực / tên văn bản** trên manifest để gắn nhãn môn: hành chính, doanh nghiệp – thương mại, dân sự, hình sự, giáo dục, thuế, kế toán, cán bộ công chức, giao thông đường bộ. (b) Ưu tiên văn bản **còn hiệu lực** và bản hợp nhất. (c) Đưa vào pipeline như nguồn `phap_luat` (đã có trong kế hoạch NS-xx, chưa có code). | 2–3 ngày code + CPU |
| 27, 30, 44, 48, 57 | `raw/stbook` (Sự thật: chủ tịch Hồ Chí Minh 147 sách, kinh điển 114, văn kiện Đảng 42, xây dựng Đảng – Nhà nước 86, pháp luật 25) | Đã OCR (O-20). Chỉ cần gắn nhãn môn theo danh mục khi tạo knowledge unit | < 1 ngày |
| 48, 27 | `raw/tulieuvankien` (14.188 mục) | Đã tải; còn thiếu code xử lý | 1–2 ngày |
| Nhiều môn phổ thông + kỹ thuật | `raw/finepdfs_edu_vi` (đã chốt lấy, NS-13), `raw/finewiki_vi` / `wiki_vi` | Chạy **bộ phân loại chủ đề** (cùng cách lọc của NS-20) gắn nhãn 58 môn. Đếm token từng môn để biết lấp được bao nhiêu trước khi tìm nguồn mới. Đặc biệt kiểm 1–10, 22–25, 32–34 | 2–3 ngày (classifier + đếm) |

### Bước 2. Tìm thêm giáo trình đại học (cho môn yếu và môn chuyên ngành)

| Ưu tiên | Môn | Hướng tìm | Tình trạng quyền |
|---|---|---|---|
| 1 | 20, 14, 17, 16, 12, 13, 18, 11 | **HUST DSpace** (dlib.hust.edu.vn, đã chốt đưa vào kế hoạch crawl, NS-10); **VOER** (voer.edu.vn: KH&CN 9.612 tài liệu, Toán – Thống kê 582); kho mở các trường (ĐHQGHN 31% mở, NS-12) | HUST: chưa rõ → quarantine; VOER: CC BY 3.0 nhưng `ai-train=no` → **phải xin phép** (thư nháp đã có trong `PERMISSION_EMAILS.md`) |
| 2 | 26, 28, 29, 50, 55, 56 | Kho luận văn / giáo trình mở của các trường kinh tế; VOER mảng kinh tế | Từng nguồn kiểm quyền trước |
| 3 | 37–42 (giáo trình) | Giáo trình luật của các trường luật thường không mở; dùng luận văn luật trong kho ĐHQGHN (`luanvan_vnu`) + án lệ (`anle`) | Luận văn: theo NS-12 |
| 4 | 51 (dược lý), 54 (mầm non) | Dược lý: bổ sung cùng nguồn Drive "Giáo trình y học" (hỏi chủ dự án nguồn gốc thư mục đó); mầm non: kho luận văn sư phạm | Kiểm quyền từng nguồn |
| 5 | 36, 49 (văn học) | Tác phẩm văn học Việt Nam **hết hạn bản quyền** (tác giả mất > 50 năm, Điều 27 Luật SHTT); Wikisource tiếng Việt (đã loại ở NS trước vì nhỏ, có thể xem lại riêng cho văn học) | Phần lớn công cộng |
| 6 | Mọi môn có trong Drive gốc | Hỏi lại chủ thư mục Drive "Tổng hợp giáo trình Đại học" (16 ngành; bản tải hiện có 14 ngành): còn ngành / thư mục nào chưa tải | Như nguồn giáo trình hiện tại |

### Bước 3. Khối phổ thông (17 môn), lỗ lớn nhất

| Phương án | Nội dung | Ưu / nhược |
|---|---|---|
| A. **Xin phép NXB Giáo dục Việt Nam** (khuyến nghị) | SGK lớp 1–12 (3 bộ sách: Kết nối tri thức, Chân trời sáng tạo, Cánh diều) trên taphuan.nxbgd.vn ở dạng ảnh flipbook. Gửi thư (nháp trong `PERMISSION_EMAILS.md`, chờ chủ dự án duyệt, NS-08); được phép thì tải và OCR bằng chuỗi VLM hiện có | Đúng nội dung nhất; phụ thuộc thời gian NXB trả lời |
| B. Lọc chủ đề từ nguồn đã chốt | `finepdfs_edu_vi`, `wiki_vi` (Bước 1) | Có ngay; nội dung tản mạn, không theo chương trình |
| C. Nguồn bài giảng giáo viên / sở GD&ĐT công khai | Tài liệu tập huấn, chương trình GDPT 2018 (Thông tư 32/2018, có trong `vbpl`: mô tả mục tiêu, nội dung từng môn) | Chương trình GDPT lấy được ngay từ `vbpl`; bài giảng thì phải kiểm quyền từng trang |
| D. Tự tạo (Nhóm D, NS-09 để sau) | Dịch / viết lại tài liệu phổ thông mở bằng LLM | Tốn GPU, phải gắn nhãn `synthetic` |

Các trang thương mại (vietjack, loigiaihay, toanmath, olm…) **không dùng**: đã loại vì bản quyền thương mại (SOURCE_CANDIDATES mục 4).

### Bước 4. Thứ tự đề xuất

1. **Tuần này:** chạy xong OCR GPU của `giao_trinh_bo_sung_v1` (lấp đầy 27, 30, 43, 46, 48). Viết bộ gắn nhãn môn cho `vbpl` và đếm văn bản theo môn 37–42, 50, 54–58.
2. **Tuần sau:** chạy bộ phân loại chủ đề trên `finepdfs_edu_vi` + `wiki_vi`, ra bảng token theo 58 môn. Chủ dự án duyệt và gửi thư xin phép NXBGD và VOER.
3. **Sau đó:** crawl HUST DSpace (NS-10) cho các môn kỹ thuật còn yếu; tìm tác phẩm văn học hết hạn bản quyền; hỏi chủ thư mục Drive về các ngành còn thiếu (y dược, kinh tế).
4. **Đo lại:** chạy lại báo cáo này sau mỗi đợt, cùng cách đo. Mục tiêu tối thiểu mỗi môn: ≥ 2 nguồn sách tiếng Việt khác nhau và ≥ 1–2 triệu ký tự.

## 5. Lưu ý về nhiễm benchmark

58 môn này là danh mục của **VMLU**, nên mọi tài liệu thêm vào theo danh sách này làm tăng nguy cơ học thuộc đề thi:
- **Không thu thập đề thi, ngân hàng câu hỏi trắc nghiệm, "600 câu hỏi sát hạch lái xe", đề thi công chức / thuế.** VMLU được dựng từ chính loại tài liệu đó. Chỉ lấy tài liệu học: giáo trình, sách, văn bản pháp luật.
- Trước khi báo điểm VMLU, phải nạp VMLU (và ViExam, VNHSGE) vào `configs/benchmarks/` để `contamination.py` quét 13-gram. Thư mục này hiện vẫn rỗng (R-16, `docs/training/SUGGESTION.md`).
- Khi báo điểm, nên tách theo môn để thấy môn nào tăng vì có thêm tài liệu, và đối chiếu với kết quả quét nhiễm.

## 6. Việc cần chủ dự án quyết

1. Có làm Bước 1 (gắn nhãn môn cho `vbpl` / `stbook`, phân loại chủ đề `finepdfs_edu_vi` + `wiki_vi`) ngay không?
2. Duyệt và gửi thư xin phép NXB Giáo dục và VOER (đã có bản nháp) để mở khối phổ thông và kỹ thuật?
3. Có nguồn nào thêm cho Drive gốc (2 ngành chưa tải: 16 ngành theo mô tả, bản tải có 14) và thư mục y học (thiếu dược lý)?
4. Mức tối thiểu mỗi môn (đề xuất ở Bước 4: ≥ 2 nguồn, ≥ 1–2 triệu ký tự) có chấp nhận không?

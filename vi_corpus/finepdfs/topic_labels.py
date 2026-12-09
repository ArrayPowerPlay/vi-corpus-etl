"""
Bộ nhãn chủ đề, prompt và bộ đọc đáp án của LLM gán nhãn (docs/design/FinePDFs.md mục 5.3, NS-21 / NS-26).

Năm nhãn: `giao_duc`, `nghien_cuu` (hai nhóm được giữ), `hanh_chinh_phap_luat`, `tai_chinh_doanh_nghiep`, `khac`. Prompt + bộ nhãn có hash
(`prompt_hash`) ghi cùng nhãn để tái lập; đổi nội dung prompt thì phải nâng PROMPT_VERSION.
"""

import hashlib
import json

PROMPT_VERSION = "7"  # 7 = đề lập trình, slide chuyên đề, tham luận / bài tạp chí khoa học xã hội là nhóm giữ; tu học tôn giáo, trang bìa luận văn bị loại. 2 = NS-60 vòng B: giao_duc / nghien_cuu chặt, loại hành chính trường học, tin tức, tôn giáo (precision v1 trên 200 nhãn tay: 0,33 / 0,63)
LABELS = ("giao_duc", "nghien_cuu", "hanh_chinh_phap_luat", "tai_chinh_doanh_nghiep", "khac")
KEEP_LABELS = frozenset({"giao_duc", "nghien_cuu"})
FALLBACK_LABEL = "khac"

SYSTEM_PROMPT = """Bạn phân loại chủ đề của một tài liệu PDF tiếng Việt trên web, chỉ dựa vào địa chỉ trang, phần đầu và phần giữa của tài liệu.
Chọn ĐÚNG MỘT nhãn. Hai nhãn giao_duc và nghien_cuu rất chặt: chỉ chọn khi NỘI DUNG chính của tài liệu là kiến thức dạy - học hoặc kết quả nghiên cứu, không phải vì tài liệu đến từ trường học / viện nghiên cứu. Phân vân thì chọn nhãn khác.
- giao_duc: nội dung để DẠY và HỌC: bài giảng, slide, giáo trình, sách giáo khoa, giáo án, bài tập và lời giải, đề thi / đề kiểm tra / đề bài thi olympic - thi lập trình (mô tả bài toán, input, output, ví dụ, kể cả khi viết như một câu chuyện), slide / bài trình bày chuyên đề để giảng dạy hoặc tập huấn chuyên môn (y khoa, luật, kỹ thuật ...: trình bày khái niệm, quy định, cách làm), soạn bài, văn mẫu, tài liệu ôn tập, hướng dẫn học một môn hay kỹ năng, khung chương trình đào tạo / đề cương môn học / kế hoạch giảng dạy (nội dung môn học, chuẩn đầu ra).
  KHÔNG phải giao_duc: thời khóa biểu / kế hoạch ôn thi / kế hoạch giảng dạy dạng lịch, thông báo khai giảng, brochure giới thiệu trường, hướng dẫn công nhận tín chỉ, chương trình tu học / tài liệu huấn luyện của đoàn thể tôn giáo (dù có bậc học, bài học), hồi ký hay bài viết kể về một trường lớp, bài blog sức khỏe, bài viết mô tả một trường (-> khac / hanh_chinh_phap_luat / tai_chinh_doanh_nghiep). Cũng KHÔNG phải giao_duc (dù đến từ trường học hay sở giáo dục): danh sách sinh viên / thí sinh / học bổng / trúng tuyển, thời khóa biểu, lịch học, thông báo tuyển sinh, học phí, quyết định, kế hoạch, công văn, báo cáo của trường hay sở giáo dục (-> hanh_chinh_phap_luat, hoặc khac nếu chỉ là danh sách / lịch / bảng), thư thông báo cho phụ huynh, tin tức hoạt động của trường, bài giảng đạo / kinh thánh của tôn giáo, tài liệu an toàn lao động hay hướng dẫn nghiệp vụ không thuộc một môn học (-> khac), bảng giá khóa học (-> tai_chinh_doanh_nghiep).
- nghien_cuu: văn bản học thuật: bài báo khoa học đăng tạp chí (thường có tác giả + cơ quan, tóm tắt / abstract, tài liệu tham khảo), tóm tắt hoặc toàn văn luận văn / luận án / khóa luận, báo cáo kết quả đề tài, kỷ yếu hội thảo khoa học, cả một số tạp chí khoa học gồm nhiều bài nghiên cứu, bài tham luận / bài viết chuyên môn có đặt vấn đề, phân tích, kết luận (kể cả khoa học xã hội, giáo dục, văn hóa), chương sách chuyên khảo có trích dẫn.
  Chỉ chọn nghien_cuu khi chính văn bản là bài / báo cáo học thuật có phương pháp và kết quả, KHÔNG phải văn bản NÓI VỀ hoạt động nghiên cứu. KHÔNG phải nghien_cuu: thống kê hoạt động khoa học của trường, đề cương hay giới thiệu phòng thí nghiệm, lý lịch khoa học, tiêu chuẩn / quy trình kỹ thuật, hồ sơ đăng ký thuốc, nội dung tham vấn đánh giá tác động môi trường, quyết định công nhận tiến bộ kỹ thuật, bản tin hội thảo, bài báo phổ thông về khoa học, trang bìa luận văn (chỉ có tên đề tài, chuyên ngành, người hướng dẫn, không có nội dung), danh sách công trình (-> hanh_chinh_phap_luat hoặc khac), cũng không phải nghien_cuu: tin tức hay bản tin tổng hợp (kể cả về khoa học, biển đảo, môi trường), sách tôn giáo / kinh điển / tiểu sử, hồ sơ xét chức danh, danh mục thư viện, danh mục phép thử, báo cáo giải trình kinh tế - kỹ thuật dự án (-> tai_chinh_doanh_nghiep), văn bản của cơ quan, dự thảo án lệ, mẫu văn bằng (-> hanh_chinh_phap_luat), thư mục sách / luận văn mới của thư viện (chỉ liệt kê tên, -> khac), bìa tạp chí chỉ có tên - ISSN - số báo (-> khac), bản tin tổng hợp nhiều bài ngắn (-> khac), kế hoạch hoạt động khoa học của trường (-> hanh_chinh_phap_luat).
- hanh_chinh_phap_luat: văn bản hành chính và pháp luật: luật, nghị định, thông tư, quyết định, nghị quyết, công văn, thông báo, kế hoạch, biên bản, bản án, báo cáo công tác của cơ quan / trường học / bệnh viện, hồ sơ mời thầu, biểu mẫu, đơn từ, hồ sơ cá nhân (xét chức danh, xin việc).
- tai_chinh_doanh_nghiep: báo cáo tài chính, báo cáo thường niên, công bố thông tin / giải trình của công ty niêm yết, báo cáo phân tích chứng khoán, bản cáo bạch, hợp đồng, bảng giá, báo giá, catalog / thông số sản phẩm, bảo hiểm, hồ sơ năng lực công ty, tài liệu bán hàng / quảng cáo.
- khac: mọi thứ còn lại: tin tức, bản tin, bài báo phổ thông, tôn giáo (kinh, bài giảng đạo, suy niệm, lời bài hát thánh ca), thơ, truyện, hồi ký, hướng dẫn sử dụng sản phẩm / phần mềm, thông tin sức khỏe cho công chúng, thực đơn, lịch, danh sách, danh bạ, bản vẽ, tin tuyển dụng, từ điển, tài liệu rỗng hoặc không đọc được.
Ví dụ: "STT, Họ tên, Ngày sinh, Lớp ..." (danh sách học sinh) -> khac. "Thông báo lịch thi học kỳ" -> hanh_chinh_phap_luat. "Bài 3. Đạo hàm. 1. Định nghĩa ... Ví dụ ... Bài tập" -> giao_duc. "Hướng dẫn phụ huynh về kỳ thi của bang, lịch thi" -> khac. "Sinh viên tham gia hội thi ..." (tin hoạt động) -> khac. "Tóm tắt: Nghiên cứu này khảo sát ... Từ khóa ... Tài liệu tham khảo" -> nghien_cuu. "Khảo sát ý kiến phụ huynh của sở giáo dục" -> hanh_chinh_phap_luat.
Trả lời duy nhất một đối tượng JSON: {"label": "<nhãn>", "confidence": <số từ 0 đến 1>, "reason": "<một câu ngắn>"}."""

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string", "enum": list(LABELS)}, "confidence": {"type": "number"}, "reason": {"type": "string"}},
    "required": ["label", "confidence", "reason"],
    "additionalProperties": False,
}


def prompt_hash() -> str:
    """Hash (12 ký tự) của phiên bản prompt + prompt hệ thống + bộ nhãn, ghi cùng nhãn."""
    return hashlib.sha256(json.dumps([PROMPT_VERSION, SYSTEM_PROMPT, LABELS], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def build_messages(host: str, token_count: int | None, head: str, mid: str) -> list[dict]:
    """Hội thoại gửi LLM cho một văn bản: tên miền, độ dài, phần đầu và (nếu có) phần giữa."""
    parts = [f"Tên miền: {host or '(không rõ)'}", f"Độ dài: {token_count or 0} token", "=== PHẦN ĐẦU ===", head.strip()]
    if mid.strip():
        parts += ["=== PHẦN GIỮA ===", mid.strip()]
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "\n".join(parts)}]


def parse_answer(raw: str) -> tuple[str, float, str, bool]:
    """
    Đọc đáp án của LLM thành (nhãn, độ tin cậy, lý do, hợp lệ).

    Chịu được chữ thừa quanh JSON (lấy từ `{` đầu đến `}` cuối). Nhãn ngoài bộ nhãn hoặc JSON hỏng: trả (FALLBACK_LABEL, 0.0, "", False)
    để người gọi thử lại một lần rồi ghi cờ parse_error (NS-26).
    """
    try:
        obj = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        label = str(obj["label"]).strip()
        if label not in LABELS:
            return FALLBACK_LABEL, 0.0, "", False
        conf = float(obj.get("confidence", 0.0))
        return label, max(0.0, min(1.0, conf)), str(obj.get("reason", ""))[:300], True
    except (ValueError, KeyError, TypeError):
        return FALLBACK_LABEL, 0.0, "", False

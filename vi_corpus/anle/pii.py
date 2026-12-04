"""
Che thông tin cá nhân còn sót trong bản án (AL-05, D5; chính sách K-37 chọn: che số định danh cá nhân, giữ dữ liệu pháp lý).

Che (thay bằng nhãn trong ngoặc vuông): số điện thoại, email, số CMND / CCCD / hộ chiếu / giấy phép lái xe đi sau từ khoá, số tài khoản ngân hàng đi sau từ khoá,
biển số xe. KHÔNG che: số hiệu bản án, ngày, số tiền, số thửa đất, mã số thuế / số đăng ký doanh nghiệp (pháp nhân; số 10 chữ số đứng sau chữ "doanh nghiệp", "mã số thuế"
... được giữ), tên người đã được toà ẩn danh sẵn ("Nguyễn Văn A").

Số điện thoại: chuỗi 10-11 chữ số bắt đầu bằng 0 (hoặc +84), có thể ngăn bằng dấu cách / chấm / gạch ở các nhóm 3-4 số; không đứng sau chữ số, dấu chấm hoặc phẩy
(để không bắt nhầm số tiền "1.012.833.333"). Nếu 60 ký tự đứng trước có từ khoá doanh nghiệp / thuế thì coi là mã số doanh nghiệp, giữ nguyên.
"""

import re

PHONE_TAG, EMAIL_TAG, ID_TAG, ACCOUNT_TAG, PLATE_TAG = "[SỐ ĐIỆN THOẠI]", "[EMAIL]", "[SỐ GIẤY TỜ]", "[SỐ TÀI KHOẢN]", "[BIỂN SỐ]"
_PHONE_BODY = r"(?:\+84|0)(?:[ .\-]?\d){9,10}(?![\d]|[.,]\d)"
_PHONE = re.compile(rf"(?<![\d.,/\-]){_PHONE_BODY}(?:[ ]?[/\-][ ]?{_PHONE_BODY})*")  # một số, hoặc nhiều số nối bằng "/" hoặc "-" ("0912941980/0913941981")
_PHONE_ONE = re.compile(_PHONE_BODY)
_BUSINESS_CTX = re.compile(r"(doanh nghiệp|mã số thuế|\bMST\b|đăng ký kinh doanh|thành lập|hợp tác xã|mã số)\s*(?:số|là)?\s*[:\-]?\s*$", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ID = re.compile(r"(?i)((?:CMND|CCCD|CMT|căn cước(?: công dân)?|chứng minh (?:nhân dân|thư)|hộ chiếu|giấy phép lái xe|GPLX|passport)"
                 r"[^\d\n]{0,50}?)(\b[A-Z]{0,2}\d[\d ]{6,17}\d\b|\b[A-Z]{1,2}\d{6,8}\b)")
_ACCOUNT = re.compile(r"(?i)((?:số tài khoản|tài khoản(?: ngân hàng)?(?: số)?|\bSTK\b)[^\d\n]{0,30}?)(\d[\d .\-]{6,20}\d)")
_PLATE = re.compile(r"(?<![\w])\d{2}[A-ZĐ]{1,2}\d?(?:[ ]?[-.][ ]?|[ ])?\d{3}[.\-]?\d{2}(?![\d\w])"
                    r"|(?<![\w])\d{2}[A-ZĐ]{1,2}\d?(?:[ ]-?[ ]?)\d{4,5}(?![\d\w])"
                    r"|(?<![\w])\d{2}[A-ZĐ]{1,2}\d?-[ ]?(?!(?:19|20)\d\d(?!\d))\d{4,5}(?![\d\w])")
# biển số xe: "51A-123.45", "30E 63713", "24B1 - 738.55" (khoảng trắng quanh dấu gạch), "30N - 6862"; "08LC-2021" (số hợp đồng + năm, gạch liền chữ) KHÔNG phải biển số
_MONEY_AFTER = re.compile(r"\s*(?:đồng|đ\b|VN[DĐ]|USD|nghìn|triệu|tỷ)", re.IGNORECASE)
_DOT_GROUPED = re.compile(r"\d{1,3}(?:\.\d{3})+")  # "50.000.000": số tiền viết theo nhóm ba chữ số, không phải số tài khoản


def _phone_sub(counts: dict, text: str):
    """Hàm thay cho _PHONE: giữ nguyên nếu ngữ cảnh 60 ký tự trước là mã số doanh nghiệp / thuế."""
    def fn(m: re.Match) -> str:
        """Thay một lần khớp số điện thoại bằng PHONE_TAG (hoặc giữ nếu là mã số doanh nghiệp)."""
        if _BUSINESS_CTX.search(text[max(0, m.start() - 60):m.start()]):
            return m.group()
        counts["phone"] = counts.get("phone", 0) + len(_PHONE_ONE.findall(m.group()))
        return _PHONE_ONE.sub(PHONE_TAG, m.group())
    return fn


_REGISTRATION_CTX = re.compile(r"(đăng ký (?:hộ )?kinh doanh|giấy chứng nhận|mã số|số đăng ký|hộ kinh doanh|giấy phép)[^\n;.]{0,14}$", re.IGNORECASE)


def _plate_sub(counts: dict, text: str):
    """Hàm thay cho _PLATE: giữ nguyên nếu 80 ký tự đứng trước nói về đăng ký kinh doanh / giấy chứng nhận ("số đăng ký hộ kinh doanh 39F8-00210" không phải biển số xe)."""
    def fn(m: re.Match) -> str:
        """Thay một lần khớp biển số bằng PLATE_TAG (hoặc giữ nếu là số đăng ký giấy tờ)."""
        if _REGISTRATION_CTX.search(text[max(0, m.start() - 80):m.start()]):
            return m.group()
        counts["plate"] = counts.get("plate", 0) + 1
        return PLATE_TAG
    return fn


def _account_sub(counts: dict):
    """Hàm thay cho _ACCOUNT: giữ nguyên nếu chuỗi số là số tiền ("tài khoản của ông ... 50.000.000 đồng", viết nhóm ba chữ số hoặc đứng trước "đồng")."""
    def fn(m: re.Match) -> str:
        """Thay một lần khớp số tài khoản bằng ACCOUNT_TAG (hoặc giữ nếu là số tiền)."""
        number = m.group(2)
        if _DOT_GROUPED.fullmatch(number) or _MONEY_AFTER.match(m.string, m.end()):
            return m.group()
        counts["account"] = counts.get("account", 0) + 1
        return m.group(1) + ACCOUNT_TAG
    return fn


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    """
    Che PII trong `text` (xem docstring module).

    Returns:
        (text đã che, {"phone", "email", "id", "account", "plate": số lần che}); chỉ khoá có số > 0.
    """
    counts: dict[str, int] = {}

    def tagged(key: str, tag: str, keep_group: bool):
        """Hàm thay: giữ phần từ khoá (group 1) nếu keep_group, thay phần số bằng tag, đếm vào counts[key]."""
        def fn(m: re.Match) -> str:
            """Thay một lần khớp."""
            counts[key] = counts.get(key, 0) + 1
            return (m.group(1) + tag) if keep_group else tag
        return fn

    text = _EMAIL.sub(tagged("email", EMAIL_TAG, False), text)
    text = _ID.sub(tagged("id", ID_TAG, True), text)
    text = _ACCOUNT.sub(_account_sub(counts), text)
    text = _PLATE.sub(_plate_sub(counts, text), text)
    text = _PHONE.sub(_phone_sub(counts, text), text)
    return text, counts

"""
Che thông tin cá nhân cho hplt2_vi: số điện thoại, email, số giấy tờ, số tài khoản, biển số xe (chủ dự án chốt che, 2026-12-14).

Dùng luật của `vi_corpus.anle.pii` (không sửa, để không đổi vân tay nguồn anle) và thêm hai việc mà chữ web cần:
- giữ nguyên ngày tháng và số thập phân: "03-03-2009 14" trên trang diễn đàn, "0.000123456" bị luật số điện thoại của bản án bắt nhầm;
- che số bàn viết kèm mã vùng: "(08) 3775 3628", "04 36340975" (trong mẫu còn sót khoảng 800 chỗ sau chữ "điện thoại / hotline").
"""

import hashlib
import re
from pathlib import Path

from vi_corpus.anle import pii as anle_pii

_DATE = re.compile(r"(?<!\d)\d{1,2}([-/.])\d{1,2}\1(?:19|20)\d\d(?!\d)")
_DECIMAL = re.compile(r"(?<![\d.,])0[.,]\d{5,}(?![\d.])")  # "0.000123456" cũng khớp luật số điện thoại của anle
_LANDLINE = re.compile(
    r"(?<![\d.,])(?:\(\s*(?:\+?84(?:[ .\-]?\d{1,3})?|0\d{1,3})\s*\)|0\d{1,3}(?=[ .\-])|\+84(?:[ .\-]?\(0\))?)"  # "(08)", "(84-4)", "(+84)", "043." / "08 ", "+84"
    r"[ .\-]{0,3}\d(?:[ .\-]{0,2}\d){5,8}(?![\d]|[.,]\d)"
)
_DASH_MOBILE = re.compile(r"(?<=-)0[35789]\d{8}(?!\d)")  # "-0976545486": luật của anle bỏ qua số đứng ngay sau gạch nối
_HOLD = 0xE000  # ký tự vùng dùng riêng giữ chỗ cho ngày tháng trong lúc che


def version() -> str:
    """Băm nội dung luật che (file này và của anle): đổi luật thì ingest chạy lại."""
    return hashlib.sha256(Path(__file__).read_bytes() + Path(anle_pii.__file__).read_bytes()).hexdigest()[:12]


def mask(text: str) -> str:
    """Chữ đã che thông tin cá nhân; ngày tháng giữ nguyên."""
    if not any(c.isdigit() for c in text) and "@" not in text:
        return text
    dates: list[str] = []

    def hold(m: re.Match) -> str:
        """Cất ngày tháng / số thập phân, trả về một ký tự giữ chỗ."""
        dates.append(m.group())
        return chr(_HOLD + len(dates) - 1) if len(dates) <= 6000 else m.group()

    out = _DECIMAL.sub(hold, _DATE.sub(hold, text))
    out, _ = anle_pii.mask_pii(out)
    out = _DASH_MOBILE.sub(anle_pii.PHONE_TAG, _LANDLINE.sub(anle_pii.PHONE_TAG, out))
    for i, date in enumerate(dates[:6000]):
        out = out.replace(chr(_HOLD + i), date, 1)
    return out

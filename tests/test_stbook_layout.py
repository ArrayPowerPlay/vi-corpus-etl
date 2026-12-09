"""Test bộ đọc bố cục trang stbook (vi_corpus.stbook.layout) trên ảnh dựng sẵn, không cần PDF."""

from PIL import Image, ImageDraw

from vi_corpus.stbook.layout import analyze


def _page(rule: str | None) -> Image.Image:
    """Trang giả 930x1400: 12 dòng thân bài, tuỳ chọn gạch ("short" / "faint" / "wide") rồi 4 dòng chữ nhỏ."""
    img = Image.new("L", (930, 1400), 255)
    draw = ImageDraw.Draw(img)
    for y in range(150, 750, 50):
        draw.rectangle([100, y, 830, y + 20], fill=0)
    if rule == "short":
        draw.rectangle([100, 800, 270, 801], fill=0)
    elif rule == "faint":
        draw.rectangle([100, 800, 270, 801], fill=190)
    elif rule == "wide":
        draw.rectangle([100, 800, 830, 801], fill=0)
    for y in range(830, 950, 30):
        draw.rectangle([100, y, 830, y + 15], fill=0)
    return img


def test_thay_gach_ngan_gach_mo_gach_dai_va_dem_dong():
    """Gạch ngắn, gạch xám nhạt, gạch dài cả bề ngang ở nửa dưới đều được nhận; không có gạch thì None; đủ 16 dòng chữ."""
    for kind in ("short", "faint", "wide"):
        result = analyze(_page(kind))
        assert result["rule"] and result["rule"][0] == 800, kind
        assert len(result["lines"]) == 16
        assert sum(1 for ln in result["lines"] if ln[0] > 800) == 4
    assert analyze(_page(None))["rule"] is None


def test_gach_dai_o_nua_tren_khong_tinh():
    """Gạch dài cả bề ngang ở nửa trên trang (gạch chân tiêu đề, viền bảng) không phải gạch chú thích."""
    img = Image.new("L", (930, 1400), 255)
    draw = ImageDraw.Draw(img)
    for y in range(150, 400, 50):
        draw.rectangle([100, y, 830, y + 20], fill=0)
    draw.rectangle([100, 440, 830, 441], fill=0)
    for y in range(470, 1200, 50):
        draw.rectangle([100, y, 830, y + 20], fill=0)
    assert analyze(img)["rule"] is None


def test_hai_tang_chu_thich_ghi_ca_hai_gach():
    """Trang hai tầng chú thích (gạch ngắn của tác giả, gạch dài của người dịch): "rules" có cả hai, "rule" là gạch thấp nhất."""
    img = Image.new("L", (930, 1400), 255)
    draw = ImageDraw.Draw(img)
    for y in range(150, 750, 50):
        draw.rectangle([100, y, 830, y + 20], fill=0)
    draw.rectangle([100, 790, 270, 791], fill=0)
    for y in (820, 850):
        draw.rectangle([100, y, 830, y + 15], fill=0)
    draw.rectangle([100, 900, 830, 901], fill=0)
    draw.rectangle([100, 930, 600, 945], fill=0)
    result = analyze(img)
    assert [r[0] for r in result["rules"]] == [790, 900]
    assert result["rule"][0] == 900

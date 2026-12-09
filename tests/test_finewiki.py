"""
Kiểm nguồn `finewiki_vi` (FineWiki, WK-02..WK-07): luật làm sạch trên ví dụ rác thật lấy từ dữ liệu (docs/sources/WIKI_SO_SANH.md), dò bài cụt,
một dòng mỗi page_id, chia phần theo row group, quality không coi LaTeX là rác, vân tay ingest không đổi với nguồn khác. Không cần mạng.
"""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import PROFILES, TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import ingest, input_files
from vi_corpus.pipeline.quality import compute_metrics, score_metrics
from vi_corpus.pipeline.runner import _OldScheme, _profiles, stage_params
from vi_corpus.finewiki.clean import clean_text
from vi_corpus.finewiki.truncation import detect


def _clean(text: str) -> str:
    """Chữ sau clean_text (bỏ bộ đếm)."""
    return clean_text(text)[0]


# ---------- làm sạch (WK-05) ----------

def test_citations_removed_real_examples():
    """Chú thích số / bảo trì bị bỏ (ví dụ thật: "Abierto Mexicano Telcel 2023", "Bolma", "Danh sách Quận trưởng Thành phố Luân Đôn")."""
    assert _clean("- 1 Bảng xếp hạng vào ngày 20 tháng 2 năm 2023.[3]") == "- 1 Bảng xếp hạng vào ngày 20 tháng 2 năm 2023."
    assert _clean("- Bolma recens Dell, 1967 [3]\n- Bolma rugosa") == "- Bolma recens Dell, 1967\n- Bolma rugosa"
    assert _clean("- 1125–1141[cần dẫn nguồn] Abericus de Vere") == "- 1125–1141 Abericus de Vere"
    assert _clean("Levoamphetamin [note 1] là một") == "Levoamphetamin là một"
    assert _clean("(2004, p. 58[liên kết hỏng]) estimates") == "(2004, p. 58) estimates"
    assert _clean("| The Guardian | [ 8 ] |") == "| The Guardian |  |"


def test_brackets_that_are_content_kept():
    """Ngoặc vuông là nội dung thật không bị đụng: năm xuất bản danh pháp, IPA, ngữ âm [a], tie-break, hoá học, trích dẫn có lược."""
    for s in ("- Bleptina menalcasalis Walker, [1859]", "Bratwurst [ˈbʁaːtvʊɐ̯st], số nhiều", "Nguyên âm vừa [ɛ] và [o] lần lượt",
              "| 6–1, 3–6, [10–7] |", "các hợp chất như [HBR2]2, chúng", "sáng da [... ] Tôi chưa", "ad nauseum [sic] đề phòng",
              "Gọi N = [n] = {1,2,...,n}.", "theo luật Grimm thì *k PIE trở thành *h [x] trong"):
        assert _clean(s) == s, s


def test_interlanguage_marker_only_after_nbsp():
    """Mã liên kết liên ngôn ngữ dính sau \\xa0 bị bỏ ("Lưu Thắng (Trung Sơn vương)"); ký hiệu ngữ âm sau dấu cách thường giữ."""
    assert _clean("- Lục Thành hầu Lưu Trinh\xa0[zh] (陆城侯刘贞), là") == "- Lục Thành hầu Lưu Trinh (陆城侯刘贞), là"
    assert _clean("âm tắc xát [ts] ở đầu") == "âm tắc xát [ts] ở đầu"


def test_page_numbers_after_sentence():
    """Số trang dính sau dấu kết câu / ngoặc kép / chú thích bị bỏ; tập(số):trang của tài liệu, giờ phút, "(3): 2007" giữ."""
    assert _clean("được tiếp cận.:202–207 Nếu phương trình") == "được tiếp cận. Nếu phương trình"
    assert _clean("chỉ chống lại người Nga.\":400–401\nCác lực") == "chỉ chống lại người Nga.\"\nCác lực"
    assert _clean("và 1.726 xe tải[31]:512 Chi phí") == "và 1.726 xe tải Chi phí"
    for s in ("Journal of Paleontology 29(6):1047-1051.", "- Cúp bóng đá Moldova (3): 2008, 2009", "1. \"Blow\" – 3:40",
              "Chỉ số phát triển con người (HDI-M): 0,775"):
        assert _clean(s) == s, s


def test_template_lines_errors_html():
    """Dòng `Bản mẫu:X`, lỗi {{#coordinates:}}, lỗi CS1, thẻ HTML sót bị bỏ (ví dụ thật: "Almaraz", "West Linn, Oregon", "Jimmy Wales")."""
    assert _clean("# Almaraz\nBản mẫu:Spanish City\nAlmaraz là một đô thị.") == "# Almaraz\nAlmaraz là một đô thị."
    out = _clean("nằm ở vị trí 45°21′55″B 122°38′28″T\ufeff / \ufeff45,36528°B 122,64111°TĐã đưa tham số không hợp lệ vào hàm {{#coordinates:}} (45.365201, -122.641024).")
    assert "coordinates" not in out and "\ufeff" not in out and "(45.365201, -122.641024)." in out
    out = _clean('- Brad Stone (1 tháng 11 năm 2005). "It\'s Like a Blog". Newsweek. {{Chú thích báo}}: Kiểm tra giá trị ngày tháng trong: |date= (trợ giúp)')
    assert out == '- Brad Stone (1 tháng 11 năm 2005). "It\'s Like a Blog". Newsweek.'
    assert _clean("Na<sub id=\"mwLA\">2</sub>O") == "Na2O"  # thẻ của công cụ dịch: giữ chữ, không chèn dấu cách (CLEAN 6)
    # Bản mẫu nằm giữa câu: giữ (chữ sau nó có thể là nội dung)
    assert "Bản mẫu:Lang-Latn" in _clean("tiếng Thái: เครื่องบิน, Bản mẫu:Lang-Latn, [kʰrɯa̯ŋ˥˩.bin]) là ban nhạc")


def test_footnote_lines_biblio_dropped_notes_kept():
    """Dòng chú thích là trích dẫn tài liệu bị bỏ; dòng ghi chú nội dung giữ chữ, bỏ dấu "1. ↑" ("ATP Finals 2022", "Kai Havertz")."""
    text = ("Bảng điểm.\n1. ↑  Tiền thưởng của nội dung đôi là mỗi đội.\n"
            "2. 1 2  \"Abbey Lee\". Next Models. Bản gốc lưu trữ ngày 22 tháng 8 năm 2008. Truy cập ngày 9 tháng 11 năm 2008.\n"
            "3. ↑  http://models.com/model_culture/50topmodels/top50.cfm")
    assert _clean(text) == "Bảng điểm.\nTiền thưởng của nội dung đôi là mỗi đội."


def test_reference_sections_and_empty_headings():
    """Mục tham khảo bị bỏ cả mục; "Liên kết" là văn xuôi (liên kết hoá học) giữ; tiêu đề rỗng bỏ, tiêu đề cha có mục con giữ."""
    text = ("# Nước\nNước là hợp chất.\n\n## Liên kết\nLiên kết hydro giữa các phân tử nước làm nước sôi ở nhiệt độ cao.\n\n"
            "## Lịch sử\n### Cổ đại\nNgười xưa dùng nước.\n\n## Trống\n\n## Sách tham khảo\n- Nguyễn Văn A, Hoá học. Nhà xuất bản Trẻ, 1992.\n\n"
            "## Liên kết\n- Website chính thức (tiếng Hàn)\n- Trang chủ Lưu trữ 2018-09-15 tại Wayback Machine")
    out = _clean(text)
    assert "## Liên kết\nLiên kết hydro" in out
    assert "## Lịch sử\n### Cổ đại" in out
    assert "## Trống" not in out and "Sách tham khảo" not in out and "Website chính thức" not in out
    assert out.count("## Liên kết") == 1


def test_nbsp_to_space():
    """`\\xa0` đổi thành dấu cách ("Abies amabilis": "30–45\\xa0m (98–148\\xa0ft)")."""
    assert _clean("mọc cao đến 30–45\xa0m (98–148\xa0ft), đôi khi") == "mọc cao đến 30–45 m (98–148 ft), đôi khi"


# ---------- công thức (WK-06) ----------

def test_math_inline_and_display():
    """`{\\displaystyle}` trong câu thành `$...$`, đứng riêng một dòng thành `$$...$$`; ngoặc vuông trong công thức không bị coi là chú thích."""
    text = ("Trong đại số sơ cấp, phương trình bậc hai là phương trình có dạng\n\n{\\displaystyle ax^{2}+bx+c=0\\,,}\n"
            "Với {\\displaystyle Y=[0,1]} là một đoạn và {\\displaystyle \\Pi (k,i)=\\min(\\{\\Pi (k-1,j)+L[j][i]\\})}.")
    out = _clean(text)
    assert "$$ax^{2}+bx+c=0\\,,$$" in out
    assert "$Y=[0,1]$" in out and "L[j][i]" in out
    assert "displaystyle" not in out


def test_math_unbalanced_left_alone():
    """Ngoặc không cân thì giữ nguyên chữ, không nuốt phần sau."""
    text = "Công thức {\\displaystyle x^{2} bị cắt. Câu sau vẫn còn."
    assert _clean(text) == text


def test_quality_does_not_flag_converted_latex():
    """Đoạn văn có nhiều công thức sau khi đổi sang $...$ không bị symbol_heavy / odd_word_length (strip_math_code bỏ công thức khỏi văn xuôi)."""
    raw = ("Trong toán học, độ lệch chuẩn của tổng thể được tính bằng công thức sau đây và được dùng rất nhiều trong thống kê ứng dụng:\n"
           "{\\displaystyle \\sigma ={\\sqrt {\\sigma ^{2}}}={\\sqrt {{\\frac {1}{N}}\\sum _{i=1}^{N}\\left(X_{i}-\\mu \\right)^{2}}}}\n"
           "Trong đó {\\displaystyle X_{i}} là phần tử thứ i của tổng thể, {\\displaystyle \\mu } là trung bình của tổng thể và N là số phần tử. "
           "Tương tự, độ lệch chuẩn của mẫu được tính bằng {\\displaystyle s={\\sqrt {{\\frac {1}{n-1}}\\sum _{i=1}^{n}(x_{i}-{\\overline {x}})^{2}}}} "
           "trong đó {\\displaystyle {\\bar {x}}} là trung bình của mẫu và n là tổng số thành phần của mẫu được chọn ra từ tổng thể ban đầu.")
    _, reasons = score_metrics(compute_metrics(_clean(raw)), "vi", PROFILES["finewiki_vi"])
    assert not {"symbol_heavy", "odd_word_length", "low_alpha", "repetitive"} & set(reasons), reasons


# ---------- bảng (WK-07) ----------

def test_table_padding_and_merged_rows():
    """Bỏ đệm ô, rút dòng kẻ; dòng ô gộp bung ra mọi cột ("Caen") chỉ giữ ô đầu; dòng mọi ô rỗng ("Chi Rắn hổ mang") bỏ; dòng số giống nhau giữ."""
    text = ("| Dữ liệu khí hậu của Caen                 | Dữ liệu khí hậu của Caen | Dữ liệu khí hậu của Caen |\n"
            "| Tháng                                    | 1                        | 2                        |\n"
            "| ---------------------------------------- | :----------------------: | -- |\n"
            "| Cao kỉ lục °C (°F)                       | 16.1 (61.0)              | 20.8 (69.4)              |\n"
            "| 0 | 0 | 0 |\n"
            "|  |   |\n"
            "| Đội | Bản mẫu:Country data SA | Tây Ấn |")
    assert _clean(text).split("\n") == [
        "| Dữ liệu khí hậu của Caen |  |  |",
        "| Tháng | 1 | 2 |",
        "| --- | :---: | --- |",
        "| Cao kỉ lục °C (°F) | 16.1 (61.0) | 20.8 (69.4) |",
        "| 0 | 0 | 0 |",
        "| Đội |  | Tây Ấn |",
    ]


# ---------- bài cụt (WK-04) ----------

_WIKITEXT = """'''Ikan bakar''' là một món ăn của [[Ẩm thực Indonesia|Indonesia]].

== Nguồn gốc và tính đại chúng ==
Nướng là một trong những phương pháp nấu ăn lâu đời nhất và sớm nhất để chế biến cá. [[Cá nước ngọt]] và hải sản là một trong những nguồn cung cấp protein chính cho cư dân trên quần đảo Indonesia, và phương pháp nướng cá vô cùng phổ biến.<ref>{{chú thích web|url=https://x|title=y}}</ref>

== Biến thể ==
Nhiều phiên bản đặc thù khác nhau tồn tại, gồm có ''ikan bakar Cianjur'' trong [[ẩm thực Sunda]], chủ yếu là nướng cá nước ngọt, chẳng hạn cá chép và cá tai tượng, và ''ikan bakar Jimbaran'' trong ẩm thực Bali, nơi cá được nướng ngay trên bãi biển.

== Tham khảo ==
{{tham khảo}} Một dòng rất dài của mục tham khảo không bao giờ có trong text của FineWiki vì mục này bị bỏ theo thiết kế, nên không được tính là thiếu.
"""


def test_truncated_article_flagged():
    """Bài chỉ còn đoạn mở đầu ("Ikan bakar") bị gắn cụt hết mục; bài đủ thì không; mục Tham khảo không tính."""
    lead = "# Ikan bakar\nIkan bakar là một món ăn của Indonesia."
    t = detect(lead, _WIKITEXT)
    assert t.truncated and t.long_sections == 2 and t.missing_sections == 2
    full = (lead + "\n\n## Nguồn gốc và tính đại chúng\nNướng là một trong những phương pháp nấu ăn lâu đời nhất và sớm nhất để chế biến cá. "
            "Cá nước ngọt và hải sản là một trong những nguồn cung cấp protein chính.\n\n## Biến thể\nNhiều phiên bản đặc thù khác nhau tồn tại, "
            "gồm có ikan bakar Cianjur trong ẩm thực Sunda.")
    assert not detect(full, _WIKITEXT).truncated
    assert not detect(lead, None).truncated


# ---------- adapter ingest (WK-02, WK-03) ----------

def _row(page_id: int, version: int, text: str, title: str = "T", wikitext: str = "") -> dict:
    """Một dòng FineWiki giả."""
    return {"text": text, "id": f"viwiki/{page_id}", "wikiname": "viwiki", "page_id": page_id, "title": title, "url": f"https://vi.wikipedia.org/wiki/{title}",
            "date_modified": "2025-01-01T00:00:00Z", "in_language": "vi", "wikidata_id": f"Q{page_id}", "bytes_html": 100, "wikitext": wikitext,
            "version": version, "infoboxes": "[]", "has_math": False}


def _write(root, files: list[list[dict]], row_group_size: int = 2):
    """Ghi các file parquet giả vào đúng đường dẫn của nguồn finewiki_vi."""
    base = root / SOURCES["finewiki_vi"].path
    base.mkdir(parents=True)
    for i, rows in enumerate(files):
        pq.write_table(pa.Table.from_pylist(rows), base / f"000_{i:05d}.parquet", row_group_size=row_group_size)


def _ingest(root, n=TAKE_ALL, shard=None):
    """Chạy stage ingest cho finewiki_vi."""
    return ingest(SOURCES, root, RunConfig(mix={"finewiki_vi": n}, shard=shard))


def test_one_row_per_page_id_max_version(tmp_path):
    """page_id lặp: giữ version lớn nhất (kể cả khi nằm ở file sau); hoà version thì giữ dòng đứng trước; doc_id theo page_id; meta đủ trường."""
    _write(tmp_path, [
        [_row(1, 10, "# A\nBản cũ của A[1]."), _row(2, 5, "# B\nBài B lần một."), _row(3, 7, "# C\nBài C.")],
        [_row(1, 12, "# A\nBản mới của A[1].", title="A"), _row(2, 5, "# B\nBài B lần hai."), _row(4, 1, "")],
    ])
    recs = {r["doc_id"]: r for r in _ingest(tmp_path)}
    assert sorted(recs) == ["finewiki_vi:1", "finewiki_vi:2", "finewiki_vi:3"]  # page 4 rỗng sau làm sạch bị bỏ
    assert recs["finewiki_vi:1"]["text"] == "# A\nBản mới của A."
    assert recs["finewiki_vi:2"]["text"] == "# B\nBài B lần một."
    meta = json.loads(recs["finewiki_vi:1"]["meta"])
    assert meta["page_id"] == 1 and meta["version"] == 12 and meta["title"] == "A" and meta["wikidata_id"] == "Q1"
    assert meta["url"].endswith("/A") and meta["date_modified"] and meta["has_math"] is False and meta["truncated"] is False
    assert meta["clean"] == {"citations": 1}
    assert recs["finewiki_vi:1"]["rights_status"] == "open" and "CC BY-SA 4.0" in recs["finewiki_vi:1"]["license"]


def test_shards_cover_all_and_sample(tmp_path):
    """Hợp các phần (theo row group) bằng đúng toàn bộ, không trùng; chế độ lấy mẫu trả đúng n bài khác nhau, lặp lại cùng kết quả."""
    _write(tmp_path, [[_row(i, 1, f"# P{i}\nBài số {i}.") for i in range(f * 10, f * 10 + 10)] for f in range(2)], row_group_size=3)
    whole = _ingest(tmp_path)
    parts = [r for i in range(3) for r in _ingest(tmp_path, shard=(i, 3))]
    assert len(whole) == 20
    assert sorted(r["doc_id"] for r in parts) == sorted(r["doc_id"] for r in whole)
    sample = _ingest(tmp_path, n=7)
    assert len({r["doc_id"] for r in sample}) == 7
    assert [r["doc_id"] for r in sample] == [r["doc_id"] for r in _ingest(tmp_path, n=7)]
    assert len(input_files(SOURCES["finewiki_vi"], tmp_path, chunked=False, shard=(0, 3))) == 2  # mọi phần quét page_id của mọi file


# ---------- vân tay: không đổi hành vi của nguồn khác ----------

def test_fingerprint_only_with_wiki_in_mix():
    """Phiên bản adapter wiki chỉ vào vân tay ingest khi finewiki_vi có trong --mix; cách băm cũ không thêm hồ sơ finewiki_vi vào run của nguồn khác."""
    assert "finewiki" in stage_params("ingest", RunConfig(mix={"finewiki_vi": 10}))
    assert "finewiki" not in stage_params("ingest", RunConfig(mix={"sea_pile_v2": 10}))
    cfg = RunConfig(mix={"sea_pile_v2": 10})
    old = _OldScheme(cfg.profiles, cfg.source_priority, None, None)
    assert "finewiki_vi" not in _profiles(cfg, "quality", old)
    assert "finewiki_vi" not in stage_params("dedup", cfg, old)["priority"]


def test_quality_profile_skips_font_detectors():
    """Hồ sơ finewiki_vi không loại tên làng Séc nhiều dấu (garbled_font) và đoạn có chữ Ả Rập (math_font_junk); hồ sơ mặc định vẫn loại (không đổi nguồn khác)."""
    from vi_corpus.pipeline.config import SourceProfile
    text = "# Převýšov\nPřevýšov là một làng thuộc huyện Hradec Králové, vùng Královéhradecký, Cộng hòa Séc."
    m = compute_metrics(text)
    assert "garbled_font" in score_metrics(m, "vi", SourceProfile(min_words=5))[1]
    assert "garbled_font" not in score_metrics(m, "vi", PROFILES["finewiki_vi"])[1]
    arabic = "Văn hoá Ả Rập có chữ viết riêng, ví dụ chữ الْعَرَبِيَّة là tên gọi của tiếng Ả Rập trong chính ngôn ngữ này. " * 3
    assert "math_font_junk" not in score_metrics(compute_metrics(arabic), "vi", PROFILES["finewiki_vi"])[1]


def test_value_holes_counted_not_changed():
    """Lỗ số liệu của FineWiki ("Quận Fentress, Tennessee", "Ultzama") chỉ được đếm, chữ giữ nguyên."""
    text = ("Quận Fentress là một quận thuộc tiểu bang Tennessee, Hoa Kỳ. Theo điều tra dân số năm 2000, quận có dân số người. Quận lỵ đóng ở.\n"
            "Ultzama có diện tích là ki-lô-mét vuông, dân số năm 2007 là người với mật độ người/km².")
    out, stats = clean_text(text)
    assert out == text and stats["value_holes"] == 5


def test_stray_wikilink_brackets():
    """"]]" / "[[" lẻ của liên kết hỏng ("Allophylus agbala", "Thang độ Fujita") bị bỏ; ngoặc có cặp (mã, công thức) giữ."""
    out, stats = clean_text("Allophylus agbala là một loài thực vật]] thuộc họ Sapindaceae.\n"
                            "Mái nhà bị lật; [[nhà di động bị lật ngược.\n"
                            "Mã: x = a[b[i]] + c[[1, 2]]\n"
                            "Ma trận {\\displaystyle A=[[1,2],[3,4]]} đây.")
    assert out.split("\n")[:2] == ["Allophylus agbala là một loài thực vật thuộc họ Sapindaceae.", "Mái nhà bị lật; nhà di động bị lật ngược."]
    assert "a[b[i]] + c[[1, 2]]" in out and "$A=[[1,2],[3,4]]$" in out and stats["stray_brackets"] == 2


def test_shape_labels_stub_and_table_ratio():
    """Nhãn hình dạng bài (NS-80): bài sơ khai < 50 từ thân bài (không tính tiêu đề), tỷ lệ dòng bảng trên dòng có chữ."""
    from vi_corpus.finewiki.records import shape_labels
    stub = shape_labels("# Auchmis peterseni\nAuchmis peterseni là một loài bướm đêm trong họ Noctuidae.")
    assert stub["stub"] is True and stub["body_words"] == 10 and stub["table_ratio"] == 0.0
    long = shape_labels("# A\n" + " ".join(["chữ"] * 60) + "\n| a | b |\n| --- | --- |")
    assert long["stub"] is False and long["table_ratio"] == 0.5


def test_short_wiki_articles_only_exact_dedup():
    """
    Bài wiki ngắn cùng khuôn (chỉ khác tên / số) không bị dedup mờ gộp (NS-80, fuzzy_min_words); bản y hệt vẫn bị loại;
    nguồn khác (không đặt fuzzy_min_words) vẫn dedup mờ như cũ.
    """
    from vi_corpus.pipeline import io
    from vi_corpus.pipeline.dedup import dedup_rows

    def row(doc_id, text, key):
        return io.fill({"doc_id": doc_id, "source_key": key, "source_path": "p", "source_sha256": "h", "text": text,
                        "quality_score": 90.0, "quality_band": "A", "rights_status": "open", "word_count": len(text.split()),
                        "token_count": len(text.split()), "meta": None})

    def commune(name):
        return (f"{name} là một xã thuộc tỉnh Oise trong vùng Hauts-de-France tây bắc nước Pháp. Xã này nằm ở khu vực có độ cao trung bình "
                "120 mét trên mực nước biển. Dân số năm 1999 của xã là một nghìn hai trăm người theo điều tra dân số của Pháp.")

    a, b = commune("Lierville"), commune("Maisoncelle")
    cfg = RunConfig(mix={"finewiki_vi": 10, "sea_pile_v2": 10})
    out = {r["doc_id"]: r for r in dedup_rows([row("w1", a, "finewiki_vi"), row("w2", b, "finewiki_vi"), row("w3", a, "finewiki_vi"),
                                               row("s1", a, "sea_pile_v2"), row("s2", b, "sea_pile_v2")], cfg)[0]}
    assert out["w1"]["status"] == "kept" and out["w2"]["status"] == "kept"
    assert out["w3"]["dup_kind"] == "exact"
    assert out["s1"]["dup_kind"] == "exact"  # bản web chép y hệt bài wiki: giữ bản wiki (ưu tiên 0)
    sea = {r["doc_id"]: r for r in dedup_rows([row("x1", a, "sea_pile_v2"), row("x2", b, "sea_pile_v2")], RunConfig(mix={"sea_pile_v2": 10}))[0]}
    assert sea["x2"]["dup_kind"] == "fuzzy" or sea["x1"]["dup_kind"] == "fuzzy"


def test_fuzzy_min_words_fingerprint_only_for_wiki():
    """fuzzy_min_words chỉ vào vân tay dedup của nguồn đặt khác mặc định (finewiki_vi), nguồn khác không chạy lại."""
    assert "fuzzy_min_words" in json.dumps(stage_params("dedup", RunConfig(mix={"finewiki_vi": 10})), default=str)
    assert "fuzzy_min_words" not in json.dumps(stage_params("dedup", RunConfig(mix={"sea_pile_v2": 10})), default=str)


# ---------- rác tìm được khi đọc tay mẫu pipeline (WK-12, CLEAN 6-7) ----------

def test_chess_census_and_ui_text_removed():
    """Bàn cờ, chú thích dân số tiếng Anh, Wayback, "Upload image", tuỳ chọn ảnh, tên tệp ảnh bị bỏ; chữ nội dung bên cạnh giữ (ví dụ thật)."""
    board = "|  | a | b | c | d | e | f | g | h |  |\n| 8 | a8 black rook · c8 black bishop | a8 black rook · c8 black bishop |\n| 1 |  |  | 1 |"
    assert _clean(f"Nước đi sau:\n{board}\nĐen thua.") == "Nước đi sau:\nĐen thua."
    out = _clean("| Dân số | 205 | 229 |\n| From the year 1962 on: No double counting—residents of multiple communes are counted only once. |  |  |")
    assert out == "| Dân số | 205 | 229 |"
    assert _clean("- Ogura Hyakunin Isshu, chimviet.free.fr Lưu trữ ngày 22 tháng 12 năm 2016 tại Wayback Machine") == "- Ogura Hyakunin Isshu, chimviet.free.fr"
    assert _clean("| Nhà thờ | Di tích | 08-11-1988 | Iglesia · Upload image |") == "| Nhà thờ | Di tích | 08-11-1988 | Iglesia |"
    assert _clean("| Chủ tịch | liên_kết=\\|viền Gábor Szima |") == "| Chủ tịch | Gábor Szima |"
    assert _clean("| 42 | Tập tin:Bob Casey Sr (cropped).jpg | Bob Casey Sr. |") == "| 42 |  | Bob Casey Sr. |"


def test_wiki_markup_leaks():
    """Khối bản mẫu chưa đóng, "}}" lẻ, [[a|b]], '''đậm''', thuộc tính ô bảng, thẻ của công cụ dịch được dựng thành chữ."""
    leak = "# Phyllotreta nemorum\n{{Bảng phân loại\n| name = Phyllotreta nemorum\n| regnum = Animalia\nPhyllotreta nemorum là một loài bọ cánh cứng."
    assert _clean(leak) == "# Phyllotreta nemorum\nPhyllotreta nemorum là một loài bọ cánh cứng."
    assert _clean("## Dân số\n{{Demography\n|1962 = 40\n|1968 = 50\n|}") == "## Dân số\n- 1962: 40\n- 1968: 50"
    assert _clean("tỉ lệ khoảng (~15625 [[ppm]]). Âm nhạc: [[::ru::Шварц|Isaak Shvarts]]") == "tỉ lệ khoảng (~15625 ppm). Âm nhạc: Isaak Shvarts"
    assert _clean("chiến tranh '''Đại đội độc lập''' và") == "chiến tranh Đại đội độc lập và"
    assert _clean('| 2011 | Chính mình | style="background: #FDD; color: black;" class="no table-no2"\\|Đề cử |') == "| 2011 | Chính mình | Đề cử |"
    assert _clean('nhiễm <i id="mwHg">C. difficile</i>. Tuy nhiên') == "nhiễm C. difficile. Tuy nhiên"


def test_misplaced_wikitext_ref_heading_keeps_body():
    """ "==Tham khảo==" sai chỗ (thân bài nằm dưới) chỉ bị bỏ dòng tiêu đề, không làm mất thân bài (bài "Emiri Miyasaka")."""
    out = _clean("# Emiri Miyasaka\n==Tham khảo==\nEmiri Miyasaka là đại diện của Nhật Bản tại cuộc thi Hoa hậu Hoàn vũ năm 2009.")
    assert out == "# Emiri Miyasaka\n\nEmiri Miyasaka là đại diện của Nhật Bản tại cuộc thi Hoa hậu Hoàn vũ năm 2009."
    assert _clean("Thân bài.\n\n## External links\n- Trang chủ") == "Thân bài."


def test_nested_pipes_empty_ratings_parens_county():
    """Bảng lồng "\\|" gộp thành " · ", hộp đánh giá rỗng bỏ, " ()" rỗng bỏ (trừ ô bảng), số "6" sau quận lỵ / toạ độ bỏ."""
    assert _clean("|  | \\| \\| Leptomeria \\| \\| \\| \\| Spirogardnera \\| \\| |") == "|  | Leptomeria · Spirogardnera |"
    rating = "Bài.\n| Đánh giá chuyên môn |  |\n| Nguồn đánh giá |  |\n| Nguồn | Đánh giá |\n| --- | --- |\n| AllMusic |  |\n\nTiếp."
    assert _clean(rating) == "Bài.\n\nTiếp."
    assert _clean("- Chiều cao: 5,50 m ()\n- Chiều cao:  ()") == "- Chiều cao: 5,50 m"
    assert _clean("| Ath | T | () | B |") == "| Ath | T | () | B |"
    assert _clean("Quận lỵ đóng ở Mount Ayr6. Quận lỵ là Colby.6\nXong.") == "Quận lỵ đóng ở Mount Ayr. Quận lỵ là Colby.\nXong."
    assert _clean("Quận lỵ là Alpha, diện tích 26.6 km") == "Quận lỵ là Alpha, diện tích 26.6 km"
    assert _clean("nằm ở vị trí (45.409942, -122.560180)1.") == "nằm ở vị trí (45.409942, -122.560180)."
    assert _clean("## Phân loài\n- - Liarea turriculata\n  - Liarea tu") == "## Phân loài\n- Liarea turriculata\n  - Liarea tu"
    assert _clean("| Brasil | không khung | José Bustani |") == "| Brasil |  | José Bustani |"


def test_code_blocks_restored_and_protected():
    """Khối mã vỡ mỗi từ một dòng lấy lại từ wikitext; `[1]` và "#" trong mã không bị coi là chú thích / tiêu đề."""
    text = "Ví dụ:\n```\nx\n \n=\n \n1\n;\n\n\nassert\n \nx\n \n>\n \n0\n;\n```\nXong."
    wikitext = "Ví dụ:\n<syntaxhighlight lang=\"c\">\nx = 1;\nassert x > 0;\n</syntaxhighlight>"
    assert clean_text(text, wikitext)[0] == "Ví dụ:\n```\nx = 1;\nassert x > 0;\n```\nXong."
    code = "```\n# chú thích\nprint(a[1])\n```"
    assert _clean(f"Mã:\n{code}") == f"Mã:\n{code}"


def test_mathml_tree_keeps_latex():
    """Khối ``` chứa cây MathML trải thành mỗi ký hiệu một dòng chỉ giữ công thức LaTeX ở cuối, đổi thành $$...$$."""
    tree = "\n  \n\n    \n\n      \n\n        \nx\n\n        \n≡\n\n        \n2\n\n      \n\n    \n\n    \n{\\displaystyle x\\equiv 2}\n\n  \n\n\n"
    assert _clean(f"Giải hệ\n```\n{tree}```\nXong.") == "Giải hệ\n$$x\\equiv 2$$\nXong."


def test_repeated_table_blocks_dropped():
    """Khối bảng lặp y hệt trong bài (cây {{clade}} bung ra) chỉ giữ lần đầu; khối khác nhau giữ."""
    a, b = "|  | Leptomeria |\n|  | Spirogardnera |", "|  | Dufrenoya |\n|  | Phacellaria |"
    assert _clean(f"Cây:\n\n{a}\n\n{b}\n\n{a}\n\n{b}") == f"Cây:\n\n{a}\n\n{b}"


# ---------- cứu đoạn bảng / danh sách ở stage quality (WK-13) ----------

def _score(text: str, lang: str = "vi", lang_score: float = 0.5) -> tuple[float, list[str]]:
    """Chấm điểm một đoạn finewiki_vi như annotate_quality (gồm bước cứu prose_gate)."""
    from vi_corpus.pipeline.quality import annotate_quality
    row = {"text": text, "language": lang, "source_key": "finewiki_vi", "lang_score": lang_score, "lang_mix": json.dumps({lang: 1.0})}
    annotate_quality([row], RunConfig(mix={"finewiki_vi": 1}))
    return row["quality_score"], row["reason_codes"]


def test_prose_gate_rescues_tables_and_lists():
    """Bài tiếng Việt có bảng phim tên Anh / danh sách loài Latinh / bảng dân số được giữ, mang mã structured_content."""
    films = "# Katie Findlay\nKatie Findlay (sinh ngày 28 tháng 8 năm 1990) là một nữ diễn viên người Canada.\n\n## Danh sách phim\n| Năm | Phim | Vai |\n| --- | --- | --- |\n" + \
        "\n".join(f"| 201{i} | The Dark Stranger Part {i} | Leah Garrison |" for i in range(10))
    score, codes = _score(films, "en")
    assert score >= 55 and "structured_content" in codes and "lang_not_allowed" not in codes
    species = "# Schrankia\nSchrankia là một chi bướm đêm thuộc họ Erebidae.\n\n## Các loài\n" + \
        "\n".join(f"- Schrankia species{i} Butler, 18{i:02d}" for i in range(30))
    assert _score(species, "en")[0] >= 55


def test_prose_gate_keeps_rejecting_untranslated_and_junk():
    """Đoạn văn xuôi chưa dịch (tiếng Anh) và bảng rác ô gộp bung vẫn bị loại; đoạn đang được giữ không bị đổi."""
    english = "# Torrijas\nTorrijas là một đô thị.\n" + " ".join(["This village stands very close to the ski resort in the mountains and the fiesta takes place."] * 6)
    assert "lang_not_allowed" in _score(english, "en")[1]
    junk = "\n".join("| " + " | ".join(["Rồng: 3 ⋅ Trụ: 8 ⋅ Vàng: 65k"] * 8) + f" | Trận {i} |" for i in range(20))
    assert _score(junk)[0] < 55
    fine = "Hà Nội là thủ đô của Việt Nam, có lịch sử hơn một nghìn năm và là trung tâm chính trị, văn hoá của cả nước."
    assert _score(fine, lang_score=0.99) == (100.0, [])


def test_prose_gate_fingerprint_only_for_wiki():
    """Trường prose_gate chỉ vào vân tay stage quality khi bật (nguồn khác giữ vân tay cũ)."""
    assert "prose_gate" not in json.dumps(stage_params("quality", RunConfig(mix={"sea_pile_v2": 1})))
    assert "prose_gate" in json.dumps(stage_params("quality", RunConfig(mix={"finewiki_vi": 1})))

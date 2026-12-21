"""Kiểm nguồn ccnews_vi (CCN-01): học / áp khuôn đầu cuối bài theo báo, luật cắt đuôi, ghép tiêu đề, meta của ingest, hồ sơ, ưu tiên, vân tay riêng."""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.ccnews import templates
from vi_corpus.ccnews.clean import clean_ccnews, clean_title
from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY, TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import ingest
from vi_corpus.pipeline.runner import stage_params


def test_hoc_khuon_dau_bai_va_bo_qua_cau_that():
    """Khuôn lặp ở >= min_count bài được học (đúng tới chỗ rẽ nhánh); câu mở đầu khác nhau của các bài thì không."""
    head = "Vui lòng đăng nhập hoặc đăng ký để gửi bình luận".split()
    seqs = [tuple(head + f"Bài{i} nói về giá xăng hôm nay".split()) for i in range(150)]
    seqs += [tuple(f"Ngày {i} tại TP.HCM có mưa lớn".split()) for i in range(150)]  # mở đầu thật: mỗi bài một số ngay từ từ thứ hai
    got = templates.learn_edge_templates(seqs, 100)
    assert [t["words"] for t in got] == [head]
    assert got[0]["count"] == 150


def test_khuon_ngan_hon_toi_thieu_bi_bo():
    """Chuỗi chung chỉ 3 từ ("Theo thông tin") không thành khuôn dù lặp nhiều."""
    seqs = [tuple(["Theo", "thông", "tin", f"x{i}"]) for i in range(300)]
    assert templates.learn_edge_templates(seqs, 100) == []


def test_ap_khuon_dau_cuoi_theo_bao(tmp_path):
    """Bỏ đúng khuôn của báo được khai; báo khác cùng chuỗi chữ không bị đụng; khuôn cuối đảo ngược đúng."""
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"publishers": {"a.vn": {"head": [{"words": "Facebook Google+ Twitter Email".split(), "count": 9}],
                                                   "tail": [{"words": list(reversed("Ý kiến của bạn sẽ được biên tập".split())), "count": 9}]}}}), encoding="utf-8")
    templates.load_templates.cache_clear()
    text = "Facebook Google+ Twitter Email Nội dung bài viết. Ý kiến của bạn sẽ được biên tập"
    assert templates.strip_templates(text, "a.vn", str(f)) == "Nội dung bài viết."
    assert templates.strip_templates(text, "b.vn", str(f)) == text
    assert templates.strip_templates("Nội dung. Ý kiến của bạn sẽ được biên tập trước", "a.vn", str(f)) == "Nội dung. Ý kiến của bạn sẽ được biên tập trước"
    templates.load_templates.cache_clear()


def test_tieu_de_bo_duoi_ten_bao_va_ghep_vao_dau_bai():
    """Đuôi " - VnExpress" bị bỏ; tiêu đề được ghép làm đoạn đầu; thân bài đã bắt đầu bằng tiêu đề thì không ghép lần hai."""
    assert clean_title("Giá xăng giảm mạnh - VnExpress") == "Giá xăng giảm mạnh"
    assert clean_title("Giá xăng - tăng hay giảm?") == "Giá xăng - tăng hay giảm?"
    assert clean_ccnews("Từ chiều nay các cây xăng giảm giá.", "x.vn", "Giá xăng giảm mạnh - VnExpress") == "Giá xăng giảm mạnh\n\nTừ chiều nay các cây xăng giảm giá."
    assert clean_ccnews("Giá xăng giảm mạnh\n\nTừ chiều nay các cây xăng giảm giá.", "x.vn", "Giá xăng giảm mạnh") == "Giá xăng giảm mạnh\n\nTừ chiều nay các cây xăng giảm giá."


def test_afamily_copy_link_byline_va_tin_lien_quan():
    """afamily: bỏ "Tác giả, Theo X Chia sẻ Thích 0" sau tiêu đề và khối "Copy link ... Lấy link<URL> ..." cuối bài; thân bài giữ."""
    text = ("Hà Nội: Truy tìm đối tượng bỏ chạy P.V, Theo NGƯỜI ĐƯA TIN Chia sẻ Thích 0 Khoảng 22h ngày 10/5 hai anh bị tấn công. Công an đang điều tra. "
            "Theo Pháp luật Copy linkLink bài gốc Lấy linkhttp://x.vn/a%20b Tin khác Chia sẻ Thích Vụ án")
    assert clean_ccnews(text, "afamily.vn", "Hà Nội: Truy tìm đối tượng bỏ chạy") == (
        "Hà Nội: Truy tìm đối tượng bỏ chạy\n\nKhoảng 22h ngày 10/5 hai anh bị tấn công. Công an đang điều tra. Theo Pháp luật")


def test_tin_lien_quan_chi_cat_o_cuoi_bai():
    """Khối "Tin liên quan" + tiêu đề không có dấu chấm ở cuối bài thì bỏ; giữa bài (sau đó còn nhiều câu) thì giữ."""
    cuoi = "Bài viết dài ở đây với câu. Tin liên quan Kỷ lục 38 máy bay Trung Quốc Tàu hộ vệ Anh đi qua eo biển"
    assert clean_ccnews(cuoi, "thanhnien.vn", None) == "Bài viết dài ở đây với câu."
    giua = "Tin liên quan Cái A Cái B Tờ Telegraph đưa tin Monalisa bị bắt. Cô nói rằng đó là tai nạn. Họ điều tra."
    assert clean_ccnews(giua, "thanhnien.vn", None) == giua


def test_zingnews_soha_nld_cat_duoi():
    """Quảng cáo tủ sách của zingnews, lời mời gửi tin + tag của soha, biểu mẫu mã xác nhận của nld bị cắt; câu thật trước đó giữ."""
    assert clean_ccnews('Một câu. Xong rồi. Đọc để hiểu rõ hơn lịch sử Mục Thế giới giới thiệu cuốn sách "Lẽ thường" của Paine.', "zingnews.vn", None) == "Một câu. Xong rồi."
    soha = "Hết bài. 0 Đọc tin tức mới tại Soha News.Bạn đọc có thể báo tin, gửi bài viết, clip, ảnh về email a@ttvn.vn để nhận nhuận bút. Soha News Tagsabc Tác giả"
    assert clean_ccnews(soha, "soha.vn", None) == "Hết bài."
    assert clean_ccnews("Bài hết. Từ khóa: Nhập mã xác nhận Mã xác nhận không đúng. Có lỗi.", "nld.com.vn", None) == "Bài hết."
    assert clean_ccnews("Chia sẻ về Từ khóa: cách chọn từ khóa tốt là điều quan trọng với người viết bài và còn rất nhiều điều khác nữa.", "x.vn", None).startswith("Chia sẻ về")


def _write(path, rows):
    """Ghi một file parquet có các cột của ccnews (một row group)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(rows)
    pq.write_table(pa.table({"requested_url": [r[0] for r in rows], "plain_text": [r[1] for r in rows], "published_date": ["2023-05-01"] * n,
                             "title": [r[2] for r in rows], "tags": [""] * n, "categories": [""] * n, "author": [None] * n, "sitename": ["Báo X"] * n,
                             "image_url": [None] * n, "language": ["vi"] * n, "language_score": [0.99876] * n, "responded_url": [r[0] for r in rows],
                             "publisher": [r[3] for r in rows], "warc_path": ["https://data.commoncrawl.org/crawl-data/CC-NEWS/2023/05/CC-NEWS-1-00001.warc.gz"] * n,
                             "crawl_date": ["2023-05-01T00:00:00+00:00"] * n}), path, row_group_size=2)


def test_ingest_meta_va_chia_phan(tmp_path):
    """Ingest đọc cột plain_text, ghép tiêu đề, meta có url / date / publisher / warc; chia 2 phần theo row group phủ đủ, không trùng."""
    base = tmp_path / SOURCES["ccnews_vi"].path
    _write(base / "2023_0000.parquet", [(f"https://x.vn/{i}", f"Nội dung bài số {i} dài vừa đủ.", f"Tiêu đề bài số {i} - VnExpress", "x.vn") for i in range(4)])
    read = lambda shard: list(ingest(SOURCES, tmp_path, RunConfig(mix={"ccnews_vi": TAKE_ALL}, shard=shard)))  # noqa: E731
    both = read(None)
    assert len(both) == 4
    r = next(x for x in both if "số 1 " in x["text"])
    assert r["text"] == "Tiêu đề bài số 1\n\nNội dung bài số 1 dài vừa đủ."
    m = json.loads(r["meta"])
    assert m["url"] == "https://x.vn/1" and m["date"] == "2023-05-01" and m["publisher"] == "x.vn" and m["warc"] == "CC-NEWS-1-00001.warc.gz" and m["lang_score"] == 0.999
    parts = [{x["doc_id"] for x in read((i, 2))} for i in range(2)]
    assert parts[0].isdisjoint(parts[1]) and len(parts[0] | parts[1]) == 4


def test_ho_so_uu_tien_va_van_tay_rieng():
    """Hồ sơ lấy hết + min_words 60; ưu tiên 12 (dưới mọi nguồn đã giao); khoá vân tay riêng chỉ có khi ccnews_vi có trong mix."""
    profile = PROFILES["ccnews_vi"]
    assert profile.take_all and profile.web_checks and profile.min_words == 60
    assert SOURCE_PRIORITY["ccnews_vi"] > max(SOURCE_PRIORITY[k] for k in ("fineweb2_vi", "bkai_news", "tmnam20_news", "hplt2_vi"))  # dưới mọi nguồn đã giao: không đổi verdict của chúng
    assert "ccnews_clean" in stage_params("ingest", RunConfig(mix={"ccnews_vi": TAKE_ALL}))
    assert "ccnews_clean" not in stage_params("ingest", RunConfig(mix={"fineweb2_vi": TAKE_ALL}))


def test_cau_dai_lap_trong_bai_bi_bo_lan_sau():
    """Câu >= 8 từ lặp nguyên văn bị bỏ ở các lần sau (kể cả khác hoa thường); câu ngắn lặp, bài không lặp, bài không đổi thì giữ đúng chuỗi cũ."""
    a = "Amanda Jensen được dự đoán giành vương miện từ những vòng ngoài. May mắn không mỉm cười."  # câu 2 chỉ 5 từ nên được giữ cả hai lần
    b = "Amanda Jensen được dự đoán giành vương miện từ những vòng ngoài."
    assert clean_ccnews(f"{b} {b.lower()}", "zingnews.vn", None) == b
    assert clean_ccnews(f"{a} {a.lower()}", "zingnews.vn", None) == f"{a} may mắn không mỉm cười."
    ngan = "Đúng vậy. Ai cũng biết. Đúng vậy. Xong."
    assert clean_ccnews(ngan, "x.vn", None) == ngan
    khong_doi = "Câu thứ nhất của bài dài đủ chữ.  Câu thứ hai cũng khác hẳn câu một đây."
    assert clean_ccnews(khong_doi, "x.vn", None) == khong_doi


def test_menu_afamily_bi_cat():
    """Thực đơn "Tiêu điểm ... Tư vấn giới tính" chen sau tiêu đề bị bỏ, thân bài giữ."""
    text = "Tiêu đề bài viết dài Minh Võ, Theo Trí Thức Trẻ Chia sẻ Tiêu điểm Thực phẩm chữa bệnh Chữa bệnh cùng chuyên gia Bệnh theo mùaMùa xuân Tư vấn giới tính Từ lâu loại rau này đã phổ biến."
    assert "Tiêu điểm" not in clean_ccnews(text, "afamily.vn", "Tiêu đề bài viết dài") and "Từ lâu loại rau" in clean_ccnews(text, "afamily.vn", "Tiêu đề bài viết dài")


def test_nut_chia_se_bien_the_tu_sach_znews_va_duoi_tieu_de_www():
    """Nút "Facebook Chia sẻ Google+ Twitter Email" giữa bài, quảng cáo "Tủ sách ... giúp độc giả" cuối bài, đuôi tiêu đề "- www.x.com" bị bỏ."""
    assert clean_ccnews("Nghề đu dây lau kính X.P Facebook Chia sẻ Google+ Twitter Email Nghề này nguy hiểm.", "thanhnien.vn", None) == "Nghề đu dây lau kính X.P Nghề này nguy hiểm."
    assert clean_ccnews('Vụ việc được xử lý nghiêm. Tủ sách pháp luật sẽ giúp độc giả của Znews có thể tìm đọc nhiều sách.', "znews.vn", None) == "Vụ việc được xử lý nghiêm."
    assert clean_title("Uống sữa nghệ đúng cách - www.viendongdaily.com") == "Uống sữa nghệ đúng cách"


def test_soha_ngay_gio_giadinh_ban_quyen_nld_binh_luan_danviet():
    """soha: bỏ "Tác giả | ngày giờ 0" và tiêu đề lặp; giadinh: bỏ chân trang bản quyền; nld: bỏ nút bình luận + quảng cáo cuối; danviet: bỏ ghi chú tít."""
    t = "Tiết lộ cách tránh rét smartphone Trúc Chi | 14/01/2021 18:36 0 Tiết lộ cách tránh rét smartphone Pin có thể gặp sự cố."
    assert clean_ccnews(t, "soha.vn", "Tiết lộ cách tránh rét smartphone") == "Tiết lộ cách tránh rét smartphone\n\nPin có thể gặp sự cố."
    assert clean_ccnews("Hết bài. Tùng Anh 2008 © BẢN QUYỀN THUỘC VỀ BÁO ĐIỆN TỬ GIA ĐÌNH. Cơ quan chủ quản: Tổng cục", "giadinh.net.vn", None) == "Hết bài. Tùng Anh"
    assert clean_ccnews("Hoa lan nở đẹp. Viết bình luận Southgate Tower thu hút khách hàng bởi không gian sống.", "thitruong.nld.com.vn", None) == "Hoa lan nở đẹp."
    assert clean_ccnews("Bài viết hết. (*) Thông tin chỉ mang tính tham khảo. * Tít bài đã được Dân Việt đặt lại.", "danviet.vn", None) == "Bài viết hết."


def test_khoi_lap_lien_nhau_bi_bo_lan_sau():
    """Cả sapô / thân bài chép hai lần không có dấu chấm giữa hai bản thì bản sau bị bỏ; khối lặp ngắn (< 24 từ) và bài không lặp thì giữ nguyên."""
    from vi_corpus.ccnews.clean import drop_repeated_runs
    a = ("TPO - Lời kêu gọi của Mỹ về việc tăng cường khả năng chiến đấu trước những đe dọa của Nga đã tác động đến ban lãnh đạo Ba Lan, "
         "khi mới đây quốc gia Đông Âu này đã ký kết hợp đồng trị giá 414 triệu USD Theo Russia Today")
    assert drop_repeated_runs(f"Mở đầu khác. {a} {a}") == f"Mở đầu khác. {a}"
    assert drop_repeated_runs(f"Mở đầu khác. {a} Giữa bài khác hẳn. {a} Kết thúc khác.") == f"Mở đầu khác. {a} Giữa bài khác hẳn. Kết thúc khác."
    ngan = "Đoạn ngắn lặp lại ở đây không đủ dài. Đoạn ngắn lặp lại ở đây không đủ dài."
    assert drop_repeated_runs(ngan) == ngan


def test_trang_chu_tong_hop_chi_giu_tieu_de():
    """Trang tổng hợp tiêu đề ("Tin nhanh VnExpress") chỉ còn tiêu đề (để quality loại too_short); bài thường cùng báo không bị đụng."""
    t = "Tin nhanh VnExpress - Đọc báo, tin tức online 24h"
    assert clean_ccnews("Sao Nhật 34 tuổi như gái đôi mươi / Gương mặt đẹp nhất Nhật Bản bị nghi lộ ảnh", "vnexpress.net", t) == "Tin nhanh VnExpress"
    assert "Giá xăng" in clean_ccnews("Giá xăng giảm mạnh từ chiều nay trên toàn quốc.", "vnexpress.net", "Giá xăng giảm - VnExpress")


def test_vov_bo_dong_dan_bai_khac():
    """vov.vn: dòng "VOV.VN - ..." dẫn sang bài khác dính cuối bài bị cắt, byline đứng trước được giữ."""
    t = "Nội dung chính của bài viết đã kết thúc ở đây. Kiều Anh/VOV.VN (biên dịch) Theo Sputnik VOV.VN - Một con tàu đang neo đậu ở cảng Boston bất ngờ bị sét đánh trúng."
    out = clean_ccnews(t, "vov.vn", None)
    assert "Boston" not in out and out.startswith("Nội dung chính")


def test_toa_soan_bi_chan_chi_giu_tieu_de():
    """Toà soạn trong publisher_blocklist.json (cờ bạc, spam) chỉ còn tiêu đề; báo thật không bị chặn; vân tay có mã băm danh sách."""
    from vi_corpus.ccnews.clean import blocked_publishers, clean_fingerprint
    assert "kubet66.com" in blocked_publishers() and "vnexpress.net" not in blocked_publishers()
    assert clean_ccnews("Soi kèo đêm nay. " * 40, "kubet66.com", "Soi kèo Barcelona vs Inter Milan") == "Soi kèo Barcelona vs Inter Milan"
    assert "Giá xăng" in clean_ccnews("Giá xăng giảm mạnh từ chiều nay trên toàn quốc.", "vnexpress.net", None)
    assert len(clean_fingerprint()) == 5 and clean_fingerprint()[3]


def test_vov_soha_tags_phunu_khoang_trang_va_ranh_gioi_khuon():
    """T1/T2/N1/N2/N3: vov bỏ dòng dẫn sau "PV/VOV.VN"; soha bỏ tác giả + ngày giờ + tiêu đề lặp dù tiêu đề cột khác; ghi chú phunu; chuỗi khoảng trắng dài; Từ khóa trong câu thật giữ nguyên."""
    out = clean_ccnews("Nội dung chính của bài đã kết thúc ở đây. PV/VOV.VN VOV.VN - Camera an ninh ghi lại cảnh hai tên trộm đột nhập vào cửa hàng.", "vov.vn", None)
    assert out == "Nội dung chính của bài đã kết thúc ở đây. PV/VOV.VN"
    t = "Tan vỡ dưới đôi chân Neymar, Man United rơi tự do Nara | 03/12/2020 06:10 Tan vỡ dưới đôi chân Neymar, Man United rơi tự do Sapô của bài viết nói về trận đấu."
    out = clean_ccnews(t, "soha.vn", "Tan vỡ dưới đôi chân Neymar, MU rơi tự do")
    assert "|" not in out and out.count("Neymar") == 1 and out.endswith("Sapô của bài viết nói về trận đấu.")
    assert clean_ccnews("Giờ tốt hôm nay là buổi sáng. *Bài viết chỉ mang tính chất tham khảo, chiêm nghiệm.", "phunuvagiadinh.vn", None) == "Giờ tốt hôm nay là buổi sáng."
    assert clean_ccnews("Bài viết dài. " + " " * 5000 + "Hết bài rồi nhé các bạn.", "x.vn", None) == "Bài viết dài. Hết bài rồi nhé các bạn."
    assert "Từ khóa: cách chọn từ khóa" in clean_ccnews("Chia sẻ về Từ khóa: cách chọn từ khóa cho bài viết rất quan trọng. Hãy chọn kỹ.", "thanhnien.vn", None)
    from vi_corpus.ccnews.templates import _regex
    assert _regex(["Theo", "Báo"], True).search("xyzTheo Báo") is None and _regex(["Theo", "Báo"], True).search("xyz Theo Báo")


def test_luat_vong_soat_2():
    """Các luật thêm sau vòng soát 2: đuôi kenh14, trang thẻ dantri, bình luận thanhnien, hotline soha."""
    from vi_corpus.ccnews.clean import clean_ccnews

    than = " ".join(["Đội tuyển đã thi đấu rất nỗ lực trong trận đấu tối qua trên sân nhà."] * 3)
    k14 = clean_ccnews(than + " Video News · Với việc có quốc tịch, thủ môn nọ sẽ thi đấu cho đội.", "kenh14.vn", "Tin bóng đá tối nay")
    assert "Video News" not in k14 and "thủ môn nọ" not in k14 and "thi đấu rất nỗ lực" in k14
    tn = clean_ccnews(than + " Tags: Mỹ Nhật Bản Bạn đọc phản hồi (3 nhận xét) abc@gmail.com ý kiến", "thanhnien.vn", "Tin thế giới hôm nay")
    assert "Bạn đọc phản hồi" not in tn and "abc@gmail.com" not in tn
    sh = clean_ccnews(than + " Đường dây nóng: 0943 113 999 Soha Nguyễn Văn A", "soha.vn", "Tin thể thao hôm nay")
    assert "Đường dây nóng" not in sh
    assert clean_ccnews(than, "dantri.com.vn", "Tổng hợp tin tức, video hình ảnh về bóng đá") == "Tổng hợp tin tức, video hình ảnh về bóng đá"
    pn = clean_ccnews(than + " (*) Thông tin trong bài chỉ mang tính chất chiêm nghiệm, tham khảo", "phunuvagiadinh.vn", "Tin gia đình hôm nay")
    assert "chiêm nghiệm" not in pn


def test_luat_vong_sua_cuoi():
    """Che thông tin cá nhân, đuôi phunu.nld, vnexpress, vov nhiều sapô, lời mời vietnamnet biến thể."""
    from vi_corpus.ccnews.clean import clean_ccnews

    than = " ".join(["Đội tuyển đã thi đấu rất nỗ lực trong trận đấu tối qua trên sân nhà."] * 3)
    out = clean_ccnews(than + " Liên hệ: abc.def@gmail.com hoặc 0912 345 678 để biết thêm.", "baomoi.com", "Tin bóng đá tối nay")
    assert "abc.def@gmail.com" not in out and "0912 345 678" not in out and "thi đấu rất nỗ lực" in out
    pn = clean_ccnews("Menu một Menu hai Menu ba Tiêu đề bài viết phụ nữ hôm nay " + than + " TỪ KHÓA CÁC TIN KHÁC Một tin Viết bình luận CHUYÊN TRANG PHỤ NỮ 03.01.2021 | 03:26 PM sapô", "phunu.nld.com.vn", "Tiêu đề bài viết phụ nữ hôm nay")
    assert pn.startswith("Tiêu đề bài viết") and "CÁC TIN KHÁC" not in pn and "Menu" not in pn
    vx = clean_ccnews(than + " © Copyright 1997 VnExpress, All rights reserved ® VnExpress giữ bản quyền nội dung trên website này.", "vnexpress.net", "Tin trong nước hôm nay")
    assert "Copyright" not in vx
    vov = clean_ccnews(than + " VOV.VN - " + "Sapô một bài khác rất dài. " * 5 + "VOV.VN - Sapô hai của bài khác nữa.", "vov.vn", "Tin vov hôm nay")
    assert "Sapô" not in vov


def test_vong_soat_3():
    """vov giữ thân bài sau hai sapô; homify chỉ chặn trang quảng cáo; luật "·" chỉ cho kenh14."""
    from vi_corpus.ccnews.clean import clean_ccnews

    body = " ".join(["Tiến Linh ghi cú đúp giúp đội tuyển thắng đậm trong trận chung kết lượt đi."] * 6)
    s = "VOV.VN - Sapô của bài viết nói về trận chung kết.\nVOV.VN - Sapô lặp lại của bài viết nói về trận chung kết.\n" + body
    assert "Tiến Linh ghi cú đúp" in clean_ccnews(s, "vov.vn", "Tiêu đề trận chung kết")
    t = "Ý tưởng thiết kế đầu giường: 5 điểm quan trọng | homify"
    assert "Ý tưởng" in clean_ccnews(body, "homify.vn", t) and len(clean_ccnews(body, "homify.vn", t)) > len(t) + 20
    spam = "Nha Cai Fun88: Bể tự hoại in HCm | homify"
    assert clean_ccnews(body, "homify.vn", spam) == "Nha Cai Fun88: Bể tự hoại in HCm | homify"
    lst = body + " · Chọn vào tab Details để xem thêm các thông tin chi tiết của sản phẩm."
    assert "Chọn vào tab" in clean_ccnews(lst, "plo.vn", "Tin công nghệ hôm nay")
    assert "Chọn vào tab" not in clean_ccnews(lst, "kenh14.vn", "Tin công nghệ hôm nay")

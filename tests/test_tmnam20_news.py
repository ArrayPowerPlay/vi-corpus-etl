"""Kiểm nguồn tmnam20_news (TM-01): luật bỏ rác của 8 báo, bỏ thư mục `all/`, meta có `site`, hồ sơ và ưu tiên, vân tay ingest riêng."""

import json
import unicodedata

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY, TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import ingest
from vi_corpus.pipeline.runner import stage_params
from vi_corpus.sea.reader import source_files
from vi_corpus.tmnam20_news.clean import clean_tmnam20

BODY = "Tiêu đề bài\nSapô nói về giá xăng dầu hôm nay.\nĐoạn một của bài báo nói về giá xăng.\nĐoạn hai kết thúc bằng dấu chấm."


def test_vnexpress_widget_hope_va_the_div():
    """Cặp "Hope" / "End Hope", thẻ div chủ đề và dòng liên hệ podcast bị bỏ; thân bài giữ nguyên."""
    text = ('Tiêu đề bài\nSapô nói về giá xăng dầu hôm nay.\nHope\nEnd Hope\nĐoạn một của bài báo nói về giá xăng.\n'
            '<div id="_detail_topic" class="lazier"></div>\nĐoạn hai kết thúc bằng dấu chấm.\nLiên hệ: 084 666 0123 hoặc podcast@vnexpress.net.')
    assert clean_tmnam20(text) == BODY


def test_chu_hope_don_le_trong_than_bai_duoc_giu():
    """Dòng "Hope" không đi kèm "End Hope" (tên riêng, tiêu đề phim) không bị bỏ."""
    text = "Tiêu đề\nSapô của bài viết dài đủ chữ.\nHope\nĐoạn sau nói về bộ phim."
    assert "Hope" in clean_tmnam20(text).split("\n")


def test_vtc_dong_vtc_news():
    """Dòng "(VTC News) -" đầu thân bài bị bỏ, câu có nhắc "VTC News" giữa dòng thì giữ."""
    text = "Tiêu đề bài\n\n(VTC News) -\nThủ tướng ký quyết định số 529 hôm nay.\nTheo VTC News, quyết định có hiệu lực ngay."
    out = clean_tmnam20(text)
    assert "(VTC News) -" not in out and "Theo VTC News, quyết định có hiệu lực ngay." in out


def test_dantri_chuyen_cua_toi_va_qdnd_moi_ban_doc():
    """Khuôn cuối bài của dantri (chuyên mục Chuyện của tôi) và qdnd (mời vào chuyên mục) bị bỏ."""
    text = (BODY + '\nMời bạn tham gia bình luận gỡ rối cho các bài viết trong chuyên mục "Chuyện của tôi" bằng cách gửi email về địa chỉ abc@dantri.com.vn'
            + '\nGóc "Chuyện của tôi" ghi lại những câu chuyện trong đời sống hôn nhân, tình yêu.'
            + "\n* Mời bạn đọc vào chuyên mục Dân tộc, tôn giáo xem các tin, bài liên quan")
    assert clean_tmnam20(text) == BODY


def test_vietnamnet_dong_play_va_tieu_de_lien_quan():
    """Dòng "Play" bị bỏ cùng các tiêu đề bài liên quan đứng liền trên nó (từ dòng thứ 4 trở đi); tiêu đề, sapô và câu thân bài giữ nguyên."""
    text = ("Cặp cá leo 107 kg về Bắc Ninh\nCặp cá leo nặng 107 kg được mua lại.\nVideo cặp cá leo nặng 107 kg được bắt ở Campuchia.\n"
            "Câu được cặp cá sủ vàng 'khủng' trả 1,5 tỷ chưa chịu bán\nCặp cá nhà giàu 'bay' từ Biển Hồ về Thủ đô\nĐại gia xẻ thịt cặp cá lăng 200kg làm đại tiệc\n"
            "Play\nSáng 2-8, anh Hải cho biết cặp cá về tới nhà hàng.")
    out = clean_tmnam20(text).split("\n")
    assert out == ["Cặp cá leo 107 kg về Bắc Ninh", "Cặp cá leo nặng 107 kg được mua lại.", "Video cặp cá leo nặng 107 kg được bắt ở Campuchia.",
                   "Sáng 2-8, anh Hải cho biết cặp cá về tới nhà hàng."]


def test_vietnamnet_play_khong_bo_sapo():
    """"Play" ở dòng thứ 3: tiêu đề và sapô (dòng 0, 1) không bị coi là bài liên quan."""
    text = "Tiêu đề bài báo\nSapô của bài báo\nPlay\nThân bài nói về chuyện hôm nay."
    assert clean_tmnam20(text) == "Tiêu đề bài báo\nSapô của bài báo\nThân bài nói về chuyện hôm nay."


def test_vietnamnet_sapo_bi_ngat_dong_roi_lap_lai():
    """Sapô bị ngắt thành nhiều dòng ngắn rồi lặp nguyên ở đoạn đầu thân bài: bỏ các dòng ngắt, giữ đoạn đầy đủ."""
    full = "Ngày 4/2/2015, Ngân hàng TMCP Nam Á (Nam A Bank) trao quyết định bổ nhiệm ông Nguyễn Vĩnh Lợi giữ chức Phó Tổng Giám đốc."
    text = ("Nam A Bank bổ nhiệm Phó Tổng giám đốc mới\nNgày\n4/2/2015, Ngân hàng TMCP Nam\nÁ (Nam A Bank) trao quyết định bổ nhiệm ông Nguyễn Vĩnh Lợi giữ chức Phó Tổng\n"
            f"Giám đốc.\n{full}\nÔng Lợi sinh năm 1973.")
    assert clean_tmnam20(text) == f"Nam A Bank bổ nhiệm Phó Tổng giám đốc mới\n{full}\nÔng Lợi sinh năm 1973."


def test_sapo_ngan_khong_lap_thi_giu():
    """Các dòng ngắn sau tiêu đề mà đoạn sau không bắt đầu bằng chữ của chúng (danh sách thật) thì giữ nguyên."""
    text = "Danh sách đội hình\nThủ môn\nHậu vệ\nTiền vệ\nĐội hình ra sân gồm nhiều cầu thủ trẻ của câu lạc bộ."
    assert clean_tmnam20(text) == text


def test_zingnews_khoi_cuoi_bai_va_dong_gio():
    """Khối cuối bài từ "Đọc được sách hay, hãy gửi review cho ZNews" (kèm bài liên quan) và dòng giờ cuối bài bị bỏ."""
    text = (BODY + "\nĐọc được sách hay, hãy gửi review cho ZNewsBạn đọc được một cuốn sách hay, bạn muốn chia sẻ cảm nhận."
            "\nDoanh nghiệp cùng Giải thưởng Sách Quốc gia lan tỏa sách hay, giá trịCác doanh nghiệp như VIB đang góp phần.\n14:31 8/1/2024")
    assert clean_tmnam20(text) == BODY


def test_laodong_xem_bai_viet_tai_day():
    """Dòng dẫn "Xem bài viết về ... tại đây" bị bỏ."""
    assert clean_tmnam20(BODY + "\nXem bài viết về lãi suất ngân hàng cao nhất hiện nay tại đây") == BODY


def test_luat_chung_cua_tin_bao_van_chay():
    """Sau luật riêng, luật chung của bkai_news (khối "Tin liên quan") vẫn áp."""
    assert clean_tmnam20(BODY + "\nTin liên quan\nGiá vàng tăng mạnh phiên sáng nay\nChứng khoán đỏ lửa cuối tuần") == BODY


def test_bai_sach_khong_khop_thi_giu_nguyen_chuoi():
    """Bài không dính luật nào trả về đúng chuỗi cũ (kể cả dòng trống)."""
    text = "Tiêu đề\n\nMột đoạn văn bình thường.\n\nĐoạn nữa."
    assert clean_tmnam20(text) == text
    assert clean_tmnam20("") == ""


def test_dau_vao_nfd_nhu_du_lieu_that():
    """Raw của tmnam20 ở dạng NFD (chữ có dấu tách rời); luật có chữ có dấu vẫn phải khớp và kết quả là NFC."""
    text = BODY + "\nTin liên quan\nGiá vàng tăng mạnh phiên sáng nay\nChứng khoán đỏ lửa cuối tuần\n* Mời bạn đọc vào chuyên mục Kinh tế xem các tin, bài liên quan."
    out = clean_tmnam20(unicodedata.normalize("NFD", text))
    assert out == BODY and unicodedata.is_normalized("NFC", out)


def test_baochinhphu_widget_gmt_va_tham_khao_them():
    """Dòng widget script (GMT+0700, newsrelation) và các dòng "Tham khảo thêm<tiêu đề>" cuối bài bị bỏ; câu nhắc "tham khảo" giữa bài thì giữ."""
    text = (BODY + "\nbonewsrelation  eonewsrelation Mon Mar 21 2022 18:32:44 GMT+0700 (Giờ Chuẩn Hovd) -- -- Mon Mar 21 2022 18:32:44 GMT+0700 (Giờ Chuẩn Hovd)"
            "\nBạn có thể tham khảo thêm tài liệu của Bộ để biết chi tiết nhé."
            "\nTham khảo thêmThủ tướng gặp Phó Tổng thống Hoa KỳTham khảo thêmĐề nghị Canada tạo thuận lợi hơn nữa")
    out = clean_tmnam20(text)
    assert out == BODY + "\nBạn có thể tham khảo thêm tài liệu của Bộ để biết chi tiết nhé."


def test_bo_dong_dai_lap_nguyen_van():
    """Khối mô tả ảnh bị chép lặp (vnexpress): dòng dài trùng nguyên văn bị bỏ, giữ lần đầu; dòng ngắn lặp (câu cảm thán, tên) giữ."""
    a = "Nhiếp ảnh gia Bùi Xuân Việt đến Phần Lan từ ngày 10/12 để săn ảnh tuyết và cực quang tại làng ông già Noel ở Rovaniemi."
    b = "Phần Lan là cái nôi của Giáng sinh nên rất tuyệt khi đến vào khoảng thời gian này, anh nói với phóng viên."
    text = f"Tiêu đề\nSapô của bài viết về chuyến đi.\n{a}\n{b}\nĐẹp quá\n{a}\n{b}\nĐẹp quá\nTú Nguyễn"
    assert clean_tmnam20(text) == f"Tiêu đề\nSapô của bài viết về chuyến đi.\n{a}\n{b}\nĐẹp quá\nĐẹp quá\nTú Nguyễn"


def test_vtc_ban_dan_lien_va_khoi_so_binh_luan():
    """Thân bài vtc bị chép hai lần: bản dán liền một dòng bị bỏ, bản chia đoạn giữ; khối "tiêu đề + số 0" bị bỏ."""
    paras = [" ".join(f"từ{i}x{k}" for k in range(40)) + "." for i in range(1, 9)]  # đoạn có từ vựng khác nhau (đoạn giống khuôn làm co tập cụm 6 từ)
    flat = "".join(paras).replace(". ", ".")
    related = ("Thêm thông tin BHXH tự nguyện: Giá đỡ an sinh giúp người lao động 0 Có được đóng thêm BHXH tự nguyện để hưởng lương hưu cao hơn 0 "
               "Cảnh báo trang web giả mạo Cổng dịch vụ công ngành BHXH Việt Nam 0 Chi trả lương hưu trợ cấp theo mức mới 0")
    text = "\n".join(["Tiêu đề bài", "Sapô ngắn của bài.", flat, related, *paras])
    assert len(flat) >= 600
    assert clean_tmnam20(text) == "\n".join(["Tiêu đề bài", "Sapô ngắn của bài.", *paras])


def test_dong_dai_khong_co_ban_chep_thi_giu():
    """Một dòng rất dài không có bản chép ở dòng khác (đoạn văn dài thật) thì giữ."""
    long = " ".join(f"từ{i}" for i in range(300))
    assert clean_tmnam20(f"Tiêu đề\nSapô của bài.\n{long}\nKết bài ngắn.") == f"Tiêu đề\nSapô của bài.\n{long}\nKết bài ngắn."


def test_cat_tieu_de_lien_quan_sau_dong_nguon():
    """Sau dòng "Theo X" còn vài tiêu đề bài liên quan thì cắt; "Theo X" kèm tên tác giả ngắn (dưới 4 từ) thì không cắt."""
    body = "Tiêu đề bài\nSapô của bài viết.\nĐoạn thân bài nói về trận đấu tối qua."
    text = body + "\nTheo Dân Việt\nHighlights trận Barca thắng Granada 4-0 tối qua\nArsenal ngược dòng đá bay Mèo đen khỏi FA Cup"
    assert clean_tmnam20(text) == body + "\nTheo Dân Việt"
    keep = body + "\nTheo Dân Việt\nHải Yến"
    assert clean_tmnam20(keep) == keep
    # "Nguồn: X" ở đầu bài (nguồn video) và thân bài còn dài phía sau: không cắt (lỗi đo ở qdnd vòng 1)
    video = ("Tổng Bí thư dự khai mạc kỳ họp bất thường\nSáng nay, Tổng Bí thư dự khai mạc kỳ họp.\nNguồn: Truyền hình Quốc hội\n"
             "Cùng dự có nguyên Tổng Bí thư và các đồng chí lãnh đạo Đảng, Nhà nước đến dự phiên khai mạc sáng nay.\n"
             "Quốc hội xem xét nhiều nội dung quan trọng trong kỳ họp lần này của khóa mười lăm.\nKỳ họp kéo dài trong ba ngày làm việc liên tục.")
    assert clean_tmnam20(video) == video
    # "Theo X" mở đầu một đoạn thân bài (có dấu chấm cuối) không phải dòng nguồn: không cắt
    mid = body + "\nTheo Bộ Y tế\nSố ca mắc mới trong ngày tăng so với hôm qua và tập trung ở các tỉnh phía Nam của cả nước.\nCơ quan chức năng khuyến cáo người dân đeo khẩu trang."
    assert clean_tmnam20(mid) == mid


def test_vnexpress_tieu_de_lien_quan_truoc_cau_moi_gui_bai():
    """Các tiêu đề liên quan (từ 5 từ, không dấu chấm) ngay trên câu mời gửi bài bị bỏ cùng câu mời; tên tác giả ngắn giữ."""
    body = "Tiêu đề\nSapô của bài viết về du lịch.\nĐoạn thân bài nói về chuyến đi tới Phần Lan mùa đông."
    text = body + "\nTú Nguyễn\nCắm trại ở thảo nguyên Suôi Thầu rất đẹp\nGia đình Hà Nội mê cắm trại ngủ rừng\nMời độc giả gửi bài, câu hỏi tại đây hoặc về dulich@vnexpress.net"
    assert clean_tmnam20(text) == body + "\nTú Nguyễn"


def test_quy_tu_thien_vietnamnet():
    """Lời kêu gọi ủng hộ của quỹ từ thiện VietNamNet cùng thông tin tài khoản phía sau bị cắt tới hết bài."""
    body = "Tiêu đề\nSapô của bài viết.\nHoàn cảnh em bé rất khó khăn, cần sự giúp đỡ của bạn đọc."
    text = body + "\nVietNamNet sẽ là cầu nối để bạn đọc có tấm lòng nhân ái cùng chung tay giúp đỡ.\n1. Gửi trực tiếp:\n- Phía Bắc địa chỉ: tầng 3, tòa nhà C’Land"
    assert clean_tmnam20(text) == body


def test_ban_3_cac_lop_con_sot_o_vong_2():
    """Các lớp lỗi còn sót ở vòng 2 (đo trên đoạn được giữ): widget GMT+07:00, TIN LIÊN QUAN dính liền, dòng >> mở bằng chữ số, câu mời của qdnd không có dấu *, "Thêm thông tin … 0" ngắn, ĐỌC THÊM."""
    text = (BODY + "\nFri Nov 10 2023 17:00:34 GMT+0700 (GMT+07:00) -- Fri Nov 10 2023 17:00:34 GMT+0700 (GMT+07:00)"
            "\nTIN LIÊN QUAN‘Vinh quang Việt Nam’ 2022 khẳng định bản lĩnh Việt NamVinh quang Việt Nam 2022: Phát huy"
            "\n>> 40 người dính bẫy 'nghe cuộc điện thoại, mất hàng trăm triệu\n>>"
            "\nMời bạn đọc vào chuyên mục Pháp luật xem các tin, bài liên quan."
            "\nThêm thông tin TP.HCM: Sẽ có chính sách miễn giảm khi thu phí vỉa hè 0 Chủ tịch TP.HCM chỉ đạo hoàn chỉnh"
            "\nĐỌC THÊM\"Nobel Văn học 2022 vinh danh nữ nhà văn Pháp\"\"Giải Nobel Hóa học 2022 có gì đặc biệt?\"\nXem tiếp tại đây")
    assert clean_tmnam20(text) == BODY


def test_ban_3_khong_bo_nham_cau_thuong():
    """Câu thường nhắc cùng cụm từ không bị bỏ: "Tin liên quan đến vụ việc…", "> 10 triệu", "Thêm thông tin về vụ việc sẽ được cập nhật."."""
    text = (BODY + "\nTin liên quan đến vụ việc này, cơ quan công an cho biết sẽ làm rõ."
            "\n> 10 triệu đồng là mức thu nhập bình quân của lao động nữ ở khu vực này."
            "\nThêm thông tin về vụ việc sẽ được cập nhật trong thời gian tới.")
    assert clean_tmnam20(text) == text


def test_rac_word_conditional_cua_vietnamnet():
    """Khối `[if gte mso 9]><xml>…<![endif]` của Word (kể cả dạng đã escape) bị bỏ, thân bài trước và sau giữ nguyên."""
    junk = ('[if gte mso 9]><xml>\n<o:OfficeDocumentSettings>\n<o:AllowPNG/>\n</o:OfficeDocumentSettings>\n</xml><![endif]'
            '[if gte mso 10]>\n<style>\n/* Style Definitions */\ntable.MsoNormalTable\n{mso-style-name:"Table Normal";}\n</style>\n<![endif]')
    text = "Tiêu đề bài\nSapô của bài viết.\n" + junk + "\nThân bài nói về chuyện hôm nay và các diễn biến mới nhất."
    assert clean_tmnam20(text) == "Tiêu đề bài\nSapô của bài viết.\nThân bài nói về chuyện hôm nay và các diễn biến mới nhất."
    esc = "Tiêu đề bài\nSapô của bài viết.\n&lt;!--[if gte mso 9]&gt;&lt;xml&gt; &lt;w:WordDocument&gt; &lt;![endif]--&gt;\nThân bài nói về chuyện hôm nay."
    assert "mso" not in clean_tmnam20(esc) and "Thân bài nói về chuyện hôm nay." in clean_tmnam20(esc)


def test_fuzzy_min_words_bao_ve_ban_tin_khuon():
    """Bản tin khuôn ngắn (giá Bitcoin hằng ngày 150 từ, đưa công dân về nước 237–316 từ) không dự dedup mờ; hồ sơ đặt fuzzy_min_words 320."""
    assert PROFILES["tmnam20_news"].fuzzy_min_words == 320


def test_ban_4_khoi_ie_css_word_va_bien_the():
    """Bản 4: khối điều kiện IE không có chữ mso, CSS của Word dán vào bài, dòng >> dài, "Xem tiếp tại đây.", biến thể câu mời qdnd, câu mời dính cuối dòng."""
    ie = 'Tiêu đề bài\nSapô của bài viết.\n<object classid="clsid:38481807"></object>\n<style>\nst1\\:*{behavior:url(#ieooui) }\n</style>\n<![endif]'
    assert "ieooui" not in clean_tmnam20(ie.replace("<object", "<!--[if gte vml 1]><object"))
    css = ("Siêu lừa với những dự án xuyên quốc gia\n(VietNamNet) - Sau khi vẽ ra những dự án triệu đô, ông giám đốc đã dụ được nhiều con mồi.\nHTML clipboard\n"
           "/* Style Definitions */\ntable.MsoNormalTable\n{mso-style-name:\"Table Normal\";\nmso-tstyle-rowband-size:0;}\n"
           "font-size:12.0pt;\nfont-family:\"Times New Roman\";\n@font-face\n{font-family:Wingdings;}\n"
           "Nạn nhân cho biết đã chuyển cho đối tượng hơn hai tỷ đồng trong vòng ba tháng.")
    assert clean_tmnam20(css) == ("Siêu lừa với những dự án xuyên quốc gia\n(VietNamNet) - Sau khi vẽ ra những dự án triệu đô, ông giám đốc đã dụ được nhiều con mồi.\n"
                                  "Nạn nhân cho biết đã chuyển cho đối tượng hơn hai tỷ đồng trong vòng ba tháng.")
    # không có dấu hiệu CSS trong bài thì dòng giống CSS không bị bỏ
    keep = BODY + "\nfont-size: cỡ chữ là điều người thiết kế cần cân nhắc kỹ."
    assert clean_tmnam20(keep) == keep
    long_arrow = ">>RIM ra hệ điều hành BBX cho điện thoại và tablet. " + "BBX không phải phiên bản tiếp theo của Playbook, " * 6
    assert clean_tmnam20(BODY + "\n" + long_arrow + "\nXem tiếp tại đây.\nXem thêm thông tin sản phẩm Vinamilk Sure Prevent Gold tại đây.") == BODY
    qd = BODY + "\n* Mời bạn đọc vào chuyên mục Quân sự thế giới để tiếp tục cập nhật, xem các tin, bài về vũ khí, trang bị."
    assert clean_tmnam20(qd) == BODY
    glued = BODY + "\nTin, ảnh: PHẠM KIÊN *Mời bạn đọc vào chuyên mục Quốc phòng an ninh xem các tin, bài liên quan."
    assert clean_tmnam20(glued) == BODY + "\nTin, ảnh: PHẠM KIÊN"
    split3 = BODY + "\nTHANH HẢI\n*Mời bạn đọc vào chuyên mục\nQuốc tế\nxem các tin, bài liên quan."  # biến thể thật của qdnd: câu bị ngắt thành 3 dòng
    assert clean_tmnam20(split3) == BODY + "\nTHANH HẢI"


def test_ban_6_noi_dong_ngat_cung():
    """Dòng bị ngắt cứng giữa câu được nối lại; đoạn mới / chú thích ảnh / liệt kê / tên riêng viết thường không bị dính."""
    wrapped = ("Tiêu đề bài viết cũ\nSapô của bài viết cũ có độ dài vừa phải để làm dòng đầu.\n"
               "Nghị định này quy định chi tiết nhiều nội dung quan trọng liên quan tới doanh nghiệp khoa học và\n"
               "công nghệ, trong đó có chính sách ưu đãi thuế áp dụng cho các tổ chức nghiên cứu và phát triển\n"
               "trong nước.\nĐoạn mới bắt đầu bằng chữ hoa và không bị nối vào đoạn trước đó.")
    out = clean_tmnam20(wrapped).split("\n")
    assert out[2] == ("Nghị định này quy định chi tiết nhiều nội dung quan trọng liên quan tới doanh nghiệp khoa học và công nghệ, trong đó có chính sách ưu đãi thuế "
                      "áp dụng cho các tổ chức nghiên cứu và phát triển trong nước.")
    assert out[3] == "Đoạn mới bắt đầu bằng chữ hoa và không bị nối vào đoạn trước đó." and len(out) == 4
    # chữ hoa có dấu (Đ, Ạ, Ế) là đoạn mới, không nối (lỗi của regex [a-zà-ỹ])
    para = "Tiêu đề\nSapô của bài viết.\nĐoạn một dài đủ ba mươi ký tự và không có dấu câu kết thúc\nĐoàn Việt Nam chuẩn bị tham dự phiên khai mạc."
    assert clean_tmnam20(para) == para
    # liệt kê chữ thường và tên riêng mở bằng chữ thường
    lst = "Tiêu đề\nSapô của bài viết.\nSự cần thiết phải biết sống và cống hiến cho xã hội\nb. Giải thích vấn đề\nCác mẫu iPhone mới ra mắt tuần này tại thị trường Việt Nam\niPhone 12 Pro Max là phiên bản màn hình lớn nhất."
    assert clean_tmnam20(lst) == lst
    # dòng trước ngắn (dưới 30 ký tự): không nối
    short = "Tiêu đề\nSapô của bài viết.\nMục lục\nphần một của bài viết nói về chuyện hôm nay và các diễn biến."
    assert clean_tmnam20(short) == short


def test_ban_6_podcast_va_loi_moi_zing():
    """Widget "Podcast Team / Podcast TLDR" của zingnews bị cắt tới hết bài; lời mời đọc tiếp của Tủ sách bị bỏ."""
    body = "Tiêu đề trang podcast\nMột câu sapô riêng của trang này."
    text = body + "\nPodcast Team\nPodcast TLDR\nMa thuật của Messi biến Boateng thành 'gã hề'\n11:47\n13/07/2023\nBayern thua Barca 0-3 ở Champions League 2014/15."
    assert clean_tmnam20(text) == body
    book = "Tiêu đề\nSapô của bài viết.\nNội dung bài nói về cổ phiếu Meta tăng mạnh trong năm qua.\nMời độc giả đón đọc gợi ý về các cuốn sách kinh tế thế giới tại Tủ sách kinh tế của Znews."
    assert clean_tmnam20(book) == "Tiêu đề\nSapô của bài viết.\nNội dung bài nói về cổ phiếu Meta tăng mạnh trong năm qua."


def test_ban_7_khoang_trang_la_va_cau_moi_qdnd_bien_the():
    """Raw có hai dấu cách và NBSP trong câu mời của qdnd, và biến thể có tên chuyên mục ở dòng sau: tất cả bị bỏ; mọi luật chịu được khoảng trắng lạ."""
    for inv in ["*Mời  bạn đọc vào chuyên mục Quốc phòng an ninh xem các tin, bài liên quan.",
                "Mời  bạn đọc vào chuyên mục Quốc phòng an ninh xem các tin, bài liên quan.",
                "*Mời\xa0 bạn đọc vào chuyên mục\xa0\xa0xem các tin, bài liên quan.\nQuốc phòng an ninh",
                "Mời bạn đọc vào chuyên mục\xa0\xa0xem các tin, bài liên quan.\nKinh tế"]:
        assert clean_tmnam20(BODY + "\nTin, ảnh: DUY KHÁNH\n" + inv) == BODY + "\nTin, ảnh: DUY KHÁNH", inv
    # tên chuyên mục ở dòng sau chỉ bị bỏ khi câu không có tên; có tên thì dòng kế (đoạn khác) được giữ
    keep = BODY + "\n*Mời bạn đọc vào chuyên mục Thể thao xem các tin, bài liên quan.\nTổng hợp"
    assert clean_tmnam20(keep) == BODY + "\nTổng hợp"
    # khoảng trắng lạ ở luật khác: "Mời độc giả gửi bài" và dòng "Play" có NBSP
    assert clean_tmnam20(BODY + "\nMời\xa0độc giả gửi bài, câu hỏi tại đây hoặc về dulich@vnexpress.net\nPlay\xa0") == BODY


def test_ban_8_danh_sach_ung_ho_va_dong_mui_ten_dai():
    """Bảng "Danh sách ủng hộ tuần …" của dantri chỉ giữ tiêu đề + câu giới thiệu; dòng >> dài nhiều tiêu đề, "Bài liên quan: >>", "Xem thêm tại: site" bị bỏ."""
    table = ("Danh sách ủng hộ tuần 04 tháng 03 năm 2021\nTuần qua, Báo điện tử Dân trí tiếp tục nhận được sự quan tâm của bạn đọc. Tổng số tiền bạn đọc gửi về Báo trong tuần là: 1,644,910,190 đồng.\n"
             "Ngày, tháng, năm Nội Dung Số tiền\n01/03/2021 Nguyễn Văn A ủng hộ 200.000\n01/03/2021 Trần Thị B ủng hộ 500.000")
    assert clean_tmnam20(table).split("\n") == table.split("\n")[:2]
    other = "Danh sách các trường đạt chuẩn quốc gia năm nay\nSapô của bài.\nMột đoạn thân bài nói về các trường."
    assert clean_tmnam20(other) == other
    long_arrows = ">> Galaxy Tab 10.1 bị cấm bán ở Mỹ >> Samsung Galaxy Nexus bị cấm bán tại Mỹ >> " + "Google, Samsung và Apple cùng ra tòa ở nhiều nước trên thế giới " * 12
    assert clean_tmnam20(BODY + "\n" + long_arrows + "\nBài liên quan: >> GS.VS Đặng Hữu \"Tiếc là các lãnh đạo chưa thực sự nhập cuộc\" >> GS.TS Chu Hảo\nXem thêm tại: www.tinhocngoisao.com") == BODY


def _write(path, rows):
    """Ghi một file parquet 5 cột như bản gốc, mỗi nhóm 2 dòng."""
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"title": [r[0] for r in rows], "description": [""] * len(rows), "content": [""] * len(rows),
                      "text": [r[1] for r in rows], "url": [r[2] for r in rows]})
    pq.write_table(table, path, row_group_size=2)


def test_bo_thu_muc_all_va_meta_site(tmp_path):
    """Ingest đọc 2 thư mục báo, không đọc `all/`; `meta` có url và site (tên thư mục); chia 2 phần phủ đủ không trùng."""
    base = tmp_path / SOURCES["tmnam20_news"].path
    _write(base / "dantri" / "train-00000.parquet", [(f"d{i}", f"Dantri bài {i}\nNội dung {i}.", "https://dantri.com.vn/a") for i in range(4)])
    _write(base / "vtc" / "train-00000.parquet", [(f"v{i}", f"VTC bài {i}\nNội dung {i}.", "") for i in range(2)])
    _write(base / "all" / "train-00000.parquet", [(f"x{i}", f"Bản chép {i}\nNội dung.", "") for i in range(6)])
    assert {p.parent.name for p in source_files(SOURCES["tmnam20_news"], tmp_path)} == {"dantri", "vtc"}
    read = lambda shard: ingest(SOURCES, tmp_path, RunConfig(mix={"tmnam20_news": TAKE_ALL}, shard=shard))  # noqa: E731
    both = [r for r in read(None)]
    assert len(both) == 6 and not any("Bản chép" in r["text"] for r in both)
    metas = {r["text"].split("\n")[0]: json.loads(r["meta"]) for r in both}
    assert metas["Dantri bài 0"] == {"url": "https://dantri.com.vn/a", "site": "dantri"}
    assert metas["VTC bài 1"] == {"url": "", "site": "vtc"}
    parts = [{r["doc_id"] for r in read((i, 2))} for i in range(2)]
    assert parts[0].isdisjoint(parts[1]) and len(parts[0] | parts[1]) == 6


def test_ho_so_uu_tien_va_van_tay_rieng():
    """Hồ sơ lấy hết + min_words 60; ưu tiên 10 (dưới bkai_news); khoá vân tay riêng chỉ có khi tmnam20_news có trong mix."""
    profile = PROFILES["tmnam20_news"]
    assert profile.take_all and profile.web_checks and profile.min_words == 60
    assert SOURCE_PRIORITY["tmnam20_news"] > SOURCE_PRIORITY["bkai_news"] > SOURCE_PRIORITY["fineweb2_vi"]
    with_src = stage_params("ingest", RunConfig(mix={"tmnam20_news": TAKE_ALL}))
    without = stage_params("ingest", RunConfig(mix={"fineweb2_vi": TAKE_ALL}))
    assert "tmnam20_clean" in with_src and "tmnam20_clean" not in without

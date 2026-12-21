"""Kiểm nguồn bkai_news (BKAI-01): luật bỏ khối chân bài, đọc theo row group, meta, hồ sơ và ưu tiên."""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.bkai_news.clean import clean_news
from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY, TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import ingest

BODY = "Tiêu đề bài\n\nĐoạn một của bài báo nói về giá điện.\nĐoạn hai kết thúc bằng dấu chấm."


def test_cat_khoi_tin_lien_quan_o_cuoi_bai():
    """Tiêu đề khối + các dòng giống tiêu đề tới hết bài bị cắt; thân bài giữ nguyên."""
    text = BODY + "\nTin liên quan\nGiá vàng tăng mạnh phiên sáng nay\nChứng khoán đỏ lửa cuối tuần"
    assert clean_news(text) == BODY


def test_khoi_giua_bai_chi_bo_dong_tieu_de():
    """Sau tiêu đề khối còn thân bài (câu có dấu chấm) thì chỉ bỏ dòng tiêu đề, không mất câu nào."""
    text = "A\nTIN LIÊN QUAN\nMột tiêu đề\nCâu của thân bài nối tiếp đó.\n" + "\n".join(f"Câu thứ {i} của bài." for i in range(12))
    out = clean_news(text)
    assert "TIN LIÊN QUAN" not in out and "Câu của thân bài nối tiếp đó." in out and "Câu thứ 11 của bài." in out


def test_dong_cuoi_tin_lien_quan_dinh_lien():
    """Dòng cuối "Tin liên quan <tiêu đề dính liền>" bị bỏ; câu thường bắt đầu bằng "tin liên quan" ở giữa bài thì giữ."""
    assert clean_news(BODY + "\nTin liên quan Trung Quốc từ chối đóng băng Mỹ có kế hoạch") == BODY
    mid = "A\nTin liên quan đến vụ việc này, cơ quan công an cho biết.\nB."
    assert clean_news(mid) == mid


def test_dong_khuon_va_bieu_mau_binh_luan():
    """Dòng khuôn bị bỏ nguyên dòng; biểu mẫu bình luận ở cuối bị cắt."""
    text = BODY + "\nGửi cho bạn bè\nNguồn: xevathethao.vn | Copy Link\nÝ KIẾN PHẢN HỒI CỦA BẠN\nTên của bạn\nEmail của bạn\nNhập mã"
    assert clean_news(text) == BODY


def test_bo_widget_su_kien_hong():
    """Khối "Sự kiện / tên / Cập nhật NaN... / N tin bài" bị bỏ; câu bắt đầu bằng "Sự kiện" của thân bài giữ nguyên."""
    text = "A.\nSự kiện\nDiễn biến dịch tại Việt Nam\nCập nhật NaN-NaN-NaN NaN:NaN:NaN\n12 tin bài\nSự kiện được tổ chức hôm qua."
    assert clean_news(text) == "A.\nSự kiện được tổ chức hôm qua."


def test_khong_doi_thi_tra_nguyen_chuoi():
    """Bài sạch (kể cả nhãn "Nguyên liệu:", chú thích "Video: ...") không bị đổi."""
    text = BODY + "\nNguyên liệu:\nVideo: Một clip"
    assert clean_news(text) is text and clean_news("") == ""


def _write(root, nfiles=2, per=10, rg=3):
    """Ghi vài file parquet giả đúng schema BKAI (id, link, publish.$date, text)."""
    base = root / SOURCES["bkai_news"].path
    base.mkdir(parents=True)
    for f in range(nfiles):
        rows = [{"id": 1000 * f + i, "link": f"/bai-{f}-{i}-r{i}.epi", "publish": {"$date": f"2020-01-{i + 1:02d}T00:00:00.000Z"},
                 "text": BODY + f" số {f}-{i}\nTin liên quan\nMột tiêu đề khác"} for i in range(per)]
        pq.write_table(pa.Table.from_pylist(rows), base / f"train-{f:05d}-of-{nfiles:05d}-x.parquet", row_group_size=rg)


def test_ingest_chia_phan_theo_row_group_va_meta(tmp_path):
    """Hợp các phần bằng đúng toàn bộ bài, doc_id không đổi theo số phần, meta có id / link / date, chữ đã bỏ khối chân bài."""
    _write(tmp_path)
    read = lambda shard: ingest(SOURCES, tmp_path, RunConfig(mix={"bkai_news": TAKE_ALL}, shard=shard))  # noqa: E731
    whole = read(None)
    parts = [r for i in range(3) for r in read((i, 3))]
    assert len(whole) == 20 and sorted(r["doc_id"] for r in parts) == sorted(r["doc_id"] for r in whole)
    assert len({r["doc_id"] for r in whole}) == 20
    first = whole[0]
    assert json.loads(first["meta"]) == {"id": 0, "link": "/bai-0-0-r0.epi", "date": "2020-01-01T00:00:00.000Z"}
    assert "Tin liên quan" not in first["text"] and first["text"].endswith("số 0-0")


def test_ho_so_va_uu_tien():
    """Hồ sơ lấy hết, min_words 60; ưu tiên thấp hơn mọi nguồn đã giao (số lớn hơn fineweb2_vi)."""
    profile = PROFILES["bkai_news"]
    assert profile.take_all and profile.min_words == 60 and profile.web_checks
    assert SOURCE_PRIORITY["bkai_news"] > max(v for k, v in SOURCE_PRIORITY.items() if k not in ("bkai_news", "tmnam20_news", "hplt2_vi", "cbba_toaan", "medical_vi", "ccnews_vi", "hplt3_vi", "tcvn_qcvn"))  # tmnam20_news = 10, hplt2_vi = 11, ccnews_vi = 12, cbba_toaan = 14, medical_vi = 13, đều dưới bkai_news


SAPO = "Tại các ngân hàng thương mại, sáng nay giá đô la biến động nhẹ và giá đồng nhân dân tệ giảm nhẹ."


def test_bo_sapo_lap():
    """Sapô lặp y hệt: giữ một bản; đoạn thân chứa trọn sapô: bỏ sapô, giữ đoạn dài; sapô có tiền tố toà soạn: giữ sapô."""
    assert clean_news(f"Giá đô la hôm nay biến động\n\n{SAPO}\n\n{SAPO}\nĐoạn sau.") == f"Giá đô la hôm nay biến động\n\n{SAPO}\n\nĐoạn sau."
    longer = f"{SAPO} Cụ thể, tỷ giá trung tâm tăng thêm."
    assert clean_news(f"Tiêu đề\n\n{SAPO}\n\n{longer}") == f"Tiêu đề\n\n{longer}"
    prefixed = f"VOV.VN - {SAPO}"
    assert clean_news(f"Tiêu đề\n\n{prefixed}\n\n{SAPO}\nHết.") == f"Tiêu đề\n\n{prefixed}\n\nHết."


def test_bo_tieu_de_lap_nhung_giu_doan_khac_nhau():
    """Tiêu đề lặp lại trong thân bị bỏ; hai đoạn chỉ giống phần đầu ngắn thì giữ cả."""
    title = "Thanh niên vừa chơi game vừa lái xe máy"
    assert clean_news(f"{title}\n\nSapô ngắn.\n\n{title}\nThân bài.") == f"{title}\n\nSapô ngắn.\n\nThân bài."
    text = f"Tiêu đề\n\n{SAPO}\n\nMột đoạn hoàn toàn khác của bài báo, không lặp lại gì ở trên cả."
    assert clean_news(text) is text


def test_bo_dong_dan_bai_khac():
    """">> ...", "Xem thêm: ...", "Mời độc giả xem video ...", mã JavaScript bị bỏ cả khi nằm giữa bài."""
    junk = [">> Iran dọa phong tỏa eo Hormuz", "Xem thêm: Điều kiện thi năm nay", ">>> Đọc thêm: Một bài khác", "Xem thêm video clip : Clip xử án",
            "XEM CLIP:", "{{currentAudio}}/{{ durationAudio }}", "Đừng quên theo dõi SAOstar để cập nhật những thông tin mới nhất!", "Mời quý độc giả xem video: Nét đẹp làng gốm | VTV4.", "$(function() {showvideo('v1', 'u', 465, 320);});", "Gửi bình luận"]
    assert clean_news("A.\n" + "\n".join(junk) + "\nB.") == "A.\nB."


def test_giu_cau_that_co_cum_giong_dau_hieu():
    """Câu của thân bài không bị coi là dòng dẫn; "> 10 triệu" giữ nguyên; "Từ khóa:" giữa bài giữ nguyên."""
    text = ("A.\n> 10 triệu đồng một tháng\nXem video này, nhiều người cho rằng tài xế đã sai.\nMời bạn đọc đóng góp ý kiến cho dự thảo.\n"
            "Từ khóa: là ô tìm kiếm trên trang.\nB.\nC.\nD.")
    assert clean_news(text) is text


def test_the_html_va_tags_cuoi_bai():
    """Thẻ HTML sót và &nbsp; bị bỏ; dòng "Từ khóa:" ở cuối bài bị bỏ; dấu "<" trong công thức giữ nguyên."""
    assert clean_news('<p>Giá vàng tăng.</p>\n<br class="k-br" />\n&nbsp;Hết.\nTừ khóa: vàng , giá') == "Giá vàng tăng.\n\n Hết."
    assert "a < b" in clean_news("Điều kiện a < b và c > d.\nHết.")


def test_chan_trang_va_form():
    """Nguồn: http, khối chủ đề, lời mời gửi tin, form đăng nhập, dòng giờ tường thuật bị bỏ; thân bài giữ nguyên."""
    assert clean_news("A.\nNguồn: http://a.vn/x...Nguồn: http://a.vn/x\nXem thêm chủ đề Sau sinh\nXem thêm các chủ đề HOT khác\n40 tuần thai") == "A."
    assert clean_news("A.\nMọi phản ánh, ý kiến, thông tin nóng của độc giả có thể gửi cho chúng tôi theo địa chỉ:\nEmail: a@b.vn") == "A."
    form = "A.\nhttp://daidoanket.vn/callback.aspx\nĐăng nhập để ý kiến của bạn xuất bản nhanh hơn\nThông báo\nBạn chưa nhập nội dung bình luận.\nMã xác nhận"
    assert clean_news(form) == "A."
    assert clean_news("1': Bóng lăn.\n• 2017-12-16 22:02\n2': Phạt góc.\n(Nhấp chuột để xem kích thước chuẩn)\nHết.") == "1': Bóng lăn.\n2': Phạt góc.\nHết."


def test_giu_cau_nguon_va_moi_y_kien_trong_bai():
    """"Nguồn: TTXVN" và câu thân bài bắt đầu bằng "Mọi ý kiến đóng góp" (không kết thúc bằng ":") được giữ."""
    text = "A.\nNguồn: TTXVN\nMọi ý kiến đóng góp của đại biểu sẽ được tiếp thu.\nB."
    assert clean_news(text) is text

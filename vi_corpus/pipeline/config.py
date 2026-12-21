"""
Cấu hình của pipeline: cơ cấu mẫu giữa các nguồn, hồ sơ theo nguồn (ngưỡng chất lượng, ngôn ngữ cho phép)
và các tham số làm sạch dòng, cắt đoạn, nhận diện ngôn ngữ, chấm chất lượng, dedup, gom cụm.

Mọi ngưỡng nằm ở đây (không rải trong code các stage) để chỉnh một chỗ và ghi lại được vào manifest của lần chạy.
Các ngưỡng là điểm khởi đầu, chưa hiệu chỉnh trên dữ liệu thật (R-11: hiệu chỉnh bằng điểm LLM trên ~50.000 mẫu).
"""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class SourceProfile:
    """
    Hồ sơ xử lý riêng của một nguồn.

    Attributes:
        chunked:          Nguồn là sách / tài liệu dài: luôn cắt thành đoạn ở stage prepare và lấy mẫu theo số đoạn.
        take_all:         Nguồn không chunked nhưng cho phép `--take-all` (V-27, lấy hết văn bản, không lấy mẫu) và `--shard` theo băm `id`
                          (V-28); nguồn chunked luôn cho phép. Hiện chỉ `phap_luat*`.
        split_long:       Nguồn không chunked: văn bản dài hơn chunk_max_tokens vẫn được cắt theo cùng quy tắc (D-10).
                          Tắt với hội thoại (SEA-Instruct) vì cắt sẽ làm vỡ cặp hỏi - đáp.
        min_words:        Số từ tối thiểu; ít hơn thì loại (too_short).
        max_words:        Số từ tối đa; nhiều hơn thì loại (too_long).
        min_alpha:        Tỷ lệ chữ cái tối thiểu trong ký tự không phải khoảng trắng.
        web_checks:       Bật các kiểm tra riêng của văn bản web (boilerplate, URL, dòng gạch đầu / dấu chấm lửng).
        in_doc_line_clean: Chạy xoá dòng lặp trong văn bản (D-04 mục A). Tắt với hội thoại SFT (F-01): dòng "$$", "\\[",
                          nhãn markdown lặp là nội dung; vòng lặp do mô hình sinh đã bị repeated_ngrams / duplicate_lines
                          loại cả mẫu ở stage quality.
        cross_line_clean: Xoá dòng lặp ở nhiều văn bản của cùng nguồn (D-04 mục C, chỉ dành cho nguồn web).
        keep_table_cells: Mục A không xoá dòng ngắn lặp khi nó nằm cạnh dòng ngắn khác (ô bảng trích từ PDF: mỗi ô một đoạn, giá trị lặp là nội dung, J-33 G).
        allowed_langs:    Ngôn ngữ chấp nhận; ngoài danh sách thì loại (lang_not_allowed).
        min_lang_score:   Ngưỡng lang_score (độ thuần x độ tin cậy, D-02); thấp hơn thì gắn mã low_lang_score (trừ điểm nhẹ).
        perplexity:       Chấm perplexity của đoạn bằng mô hình ngôn ngữ nhỏ (J-25 D3, vi_corpus.pipeline.quality.annotate_perplexity) làm tín hiệu thứ hai; cần
                          RunConfig.perplexity_model. Mới dùng cho bài báo khoa học.
        odd_words:        Bật chỉ số "từ lạ" (J-22 (3) C, vi_corpus.pipeline.quality.annotate_odd_words): đoạn tiếng Việt có tỷ lệ từ
                          lạ cao bị loại (odd_words). Cần tập âm tiết (RunConfig.syllables); mới dùng cho bài báo khoa học.
        rep_soft:         Ngưỡng mềm rep_trigram của mã `repetitive` (trừ 20 điểm). Mặc định 0,3 (văn xuôi web); văn bản pháp luật có
                          câu khuôn ("Căn cứ ... số ...") nên nâng lên (V-32). Ngưỡng cứng `repeated_ngrams` (0,5) không đổi.
        rep_hard:         Ngưỡng cứng rep_trigram của mã `repeated_ngrams` (loại cả đoạn). Mặc định 0,5; pháp luật 0,9: đo vòng 1,
                          đoạn văn xuôi pháp luật ở 0,5-0,8 (danh sách "Căn cứ", ghi chú sửa đổi, danh mục TTHC) là nội dung thật.
        rep_raw_hard:     Ngưỡng cứng rep_trigram_raw (văn bản gốc kể cả bảng / công thức). Mặc định 0,8.
        digit_soft:       Ngưỡng mềm tỷ lệ chữ số của `digit_heavy` (trừ 15 điểm). Mặc định 0,3; bảng mức phạt / biểu thuế nâng lên.
        symbol_soft:      Ngưỡng mềm tỷ lệ ký hiệu của `symbol_heavy` (trừ 15 điểm). Mặc định 0,35.
        font_checks:      Bật hai mã cứng dò chữ hỏng do font / OCR: math_font_junk (chữ Ấn Độ / Ả Rập / Thái) và lost_diacritics (mất dấu).
                          Tắt với hội thoại SFT (SEA-Instruct, vòng 1 SEA-4k): bản dịch Thái / Sanskrit, tên biến trong code, LaTeX là nội dung thật
                          chứ không phải rác font, trong khi nguồn này không đi qua OCR / PDF nên không có lỗi font để dò.
        nodiac_hard:      Ngưỡng cứng của lost_diacritics (tỷ lệ từ trần thông dụng). Mặc định 0,02 (trang PDF); fineweb2_vi 0,05 (FW-L1). Chỉ vào vân tay khi khác mặc định.
        junk_min_share:   math_font_junk chỉ áp khi chữ Ấn Độ / Ả Rập / Thái chiếm ít nhất tỷ lệ này trên ký tự không trắng (mặc định 0 = chỉ cần đủ số ký tự).
                          FinePDFs đặt 0,15 (đọc tay: Việt + Ả Rập 1-10% là nội dung thật): sách Việt có trích dẫn Ả Rập (Qur'an) / Thái là nội dung thật, chỉ đoạn toàn rác font mới bị loại (FP-A, NS-60).
        garbled_check:    Bật mã cứng garbled_font (từ có >= 2 dấu thanh, lỗi font PDF, J-10). Tắt với nguồn không đi qua PDF / OCR mà có nhiều tên riêng nước ngoài
                          nhiều dấu (finewiki_vi: "Převýšov", "Csákvár" bị coi là chữ hỏng, WK-08). Mặc định bật; chỉ vào vân tay khi tắt.
        dedup_group:      Nhóm dedup: "cpt" dedup toàn cục giữa mọi nguồn, "sft" (hỏi - đáp) chỉ dedup trong nhóm của mình (Q4).
        dedup_ident:      Dedup mờ theo định danh (V-33, văn bản pháp luật): mỗi văn bản mang ident = số hiệu + năm + ngày ban hành (`vi_corpus.pipeline.dedup.doc_ident`)
                          và ngưỡng gộp mờ phụ thuộc quan hệ ident của hai văn bản (`RunConfig.ident_thresholds`), vì văn bản pháp luật khác nhau cùng khuôn
                          ("Lệnh công bố Luật X", "quyết định chức năng Trường THPT X") có Jaccard 0,8-0,98 mà không phải bản trùng.
        fuzzy_min_words:  Văn bản (tổng số từ các đoạn còn giữ) dưới số từ này KHÔNG dự dedup mờ (không có chữ ký MinHash, ở cả vòng 1 lẫn vòng 2 toàn cục),
                          chỉ bị loại khi trùng y hệt (sha256) hoặc bị bao hàm theo đoạn văn. 0 = tắt (mặc định). finewiki_vi: bài sơ khai theo khuôn
                          ("X là một loài ốc biển trong họ Conidae.") chỉ khác tên / số nên Jaccard >= 0,8 mà là các bài khác nhau (WK-08, NS-80).
    """

    chunked: bool = False
    take_all: bool = False
    split_long: bool = True
    min_words: int = 50
    max_words: int = 100_000
    min_alpha: float = 0.55
    web_checks: bool = False
    in_doc_line_clean: bool = True
    cross_line_clean: bool = False
    keep_table_cells: bool = False
    allowed_langs: tuple[str, ...] = ("vi",)
    min_lang_score: float = 0.65
    odd_words: bool = False
    perplexity: bool = False
    rep_soft: float = 0.3
    rep_hard: float = 0.5
    rep_raw_hard: float = 0.8
    digit_soft: float = 0.3
    symbol_soft: float = 0.35
    font_checks: bool = True
    dedup_group: str = "cpt"
    dedup_ident: bool = False
    junk_min_share: float = 0.0
    garbled_check: bool = True
    fuzzy_min_words: int = 0
    nodiac_hard: float = 0.02
    prose_gate: bool = False  # finewiki_vi (WK-13): đoạn bảng / danh sách bị band D được chấm lại trên phần văn xuôi (vi_corpus/finewiki/gate.py)


PROFILES: dict[str, SourceProfile] = {
    "sea_pile_v2": SourceProfile(web_checks=True, cross_line_clean=False, take_all=True),
    "sea_lion_pile_v1": SourceProfile(web_checks=True, cross_line_clean=False, take_all=True),
    # hội thoại hay chứa code / LaTeX / bản dịch ngoại ngữ nên cho phép cả "en" (fastText chấm code là en điểm thấp) và tắt dò lỗi font
    "sea_instruct_2602": SourceProfile(split_long=False, min_words=5, min_alpha=0.4, in_doc_line_clean=False,
                                       allowed_langs=("vi", "en"), font_checks=False, dedup_group="sft", take_all=True),
    # chỉ giữ tiếng Việt và tiếng Anh (O-30 mục 1); đoạn có ngôn ngữ chính khác (Lào, Nga, Tây Ban Nha ...) bị loại
    # ở stage quality bằng mã lang_not_allowed. Lọc theo đoạn (~2 trang), nên cuốn ngoại ngữ bị loại gần hết còn
    # trang ngoại ngữ lẻ trong sách tiếng Việt chỉ mất khi cả đoạn là ngoại ngữ.
    # stbook: OCR bằng VLM thỉnh thoảng bịa chữ vô nghĩa (trang chụp ảnh, bảng xoay ngang) nên bật odd_words.
    "stbook": SourceProfile(chunked=True, min_words=80, allowed_langs=("vi", "en"), odd_words=True),
    # giữ sách tiếng Anh (P-08); ngưỡng lang_score thấp hơn vì giáo trình hay trộn Việt - Anh
    "giao_trinh": SourceProfile(chunked=True, min_words=80, allowed_langs=("vi", "en"), min_lang_score=0.5),
    # bài báo khoa học: giữ cả bản Việt và bản Anh (R-26, P-08); ngưỡng là điểm khởi đầu như giáo trình, chưa kiểm trên bài thật
    "vjol": SourceProfile(chunked=True, min_words=80, allowed_langs=("vi", "en"), min_lang_score=0.5, odd_words=True,
                           perplexity=True, keep_table_cells=True),
}
# VISTA là bài báo khoa học như VJOL (VS-02): cùng bộ xử lý, cùng hồ sơ ngưỡng (điểm khởi đầu, chưa kiểm trên bài VISTA thật, bước V3).
PROFILES["vista"] = PROFILES["vjol"]
# Văn bản pháp luật (V-26, NS-38): chữ đã có sẵn (không chunk theo trang), giữ cả khối dài; điều luật lặp khuôn mẫu là nội dung nên không
# xoá dòng lặp liên văn bản. Ngưỡng là điểm khởi đầu, chưa kiểm trên dữ liệu thật.
# Vòng 2 (TASKS.md E6, NS-43): ngưỡng nới theo mẫu đọc tay vòng 1 (văn xuôi pháp luật lặp khuôn là thật; bảng số liệu là nội dung).
# V-33 (NS-44): dedup mờ theo định danh (dedup_ident), vì ở ngưỡng 0,8 chung ~58% văn bản bị gộp trong riêng bảng site là văn bản khác nhau cùng khuôn.
PROFILES["phap_luat"] = SourceProfile(min_words=30, cross_line_clean=False, min_alpha=0.35, rep_soft=0.5, rep_hard=0.9,
                                      rep_raw_hard=0.9, digit_soft=0.45, dedup_ident=True, take_all=True)
PROFILES["phap_luat_legacy"] = PROFILES["phap_luat"]
# Bản án / án lệ (AL-07, NS-49): chữ đã tách từ PDF và nối dòng thành đoạn (vi_corpus.anle.clean), lấy hết (take_all), văn bản dài (tối đa ~220 nghìn ký tự) cắt theo token.
# Điểm khởi đầu, ngưỡng chưa kiểm trên dữ liệu thật (vòng 1, TASKS.md mục F): văn bản pháp lý lặp khuôn ("Căn cứ", "Hội đồng xét xử nhận thấy") và nhiều số liệu,
# nên dùng ngưỡng nới như phap_luat; không xoá dòng lặp liên văn bản (khuôn bản án là nội dung); dedup mờ theo số hiệu + năm + ngày (dedup_ident, như phap_luat).
PROFILES["anle"] = SourceProfile(min_words=30, cross_line_clean=False, min_alpha=0.35, rep_soft=0.5, rep_hard=0.9,
                                 rep_raw_hard=0.9, digit_soft=0.45, dedup_ident=True, take_all=True)
# tulieuvankien (TL-20): văn kiện Đảng, QPPL, sách chính trị, tin / tiểu sử; chunk theo trang như giáo trình, ngưỡng pháp luật cho văn bản
# ngắn (nghị quyết, công văn). dedup_ident: văn bản có số hiệu + ngày so với vbpl theo định danh (TL-23); sách / tin không có ident ("")
# nên chỉ gộp khi gần như y hệt (ngưỡng thứ ba của ident_thresholds). Điểm khởi đầu, chưa kiểm trên dữ liệu thật.
PROFILES["tulieuvankien"] = SourceProfile(chunked=True, take_all=True, min_words=30, cross_line_clean=False, min_alpha=0.35, rep_soft=0.5,
                                          rep_hard=0.9, rep_raw_hard=0.9, digit_soft=0.45, dedup_ident=True,
                                          allowed_langs=("vi", "en"), min_lang_score=0.5)
# FinePDFs (docs/design/FinePDFs.md mục 7): chữ đã trích sẵn nhưng dài (sách, báo cáo hàng nghìn trang), nên chunked + take_all như giáo trình; giữ cả tiếng Anh
# (NS-28); docling ra bảng markdown nên keep_table_cells. Ngưỡng là điểm khởi đầu, chưa kiểm trên dữ liệu thật (bước F3a).
PROFILES["finepdfs_edu_vi"] = SourceProfile(chunked=True, take_all=True, min_words=80, allowed_langs=("vi", "en"), min_lang_score=0.5,
                                            keep_table_cells=True, junk_min_share=0.15)
PROFILES["finepdfs_vi"] = PROFILES["finepdfs_edu_vi"]

# FineWeb-2: văn bản web, cùng hồ sơ với SEA-PILE (ngưỡng chưa kiểm riêng trên FineWeb-2).
# nodiac_hard 0,05 (FW-L1, đọc tay 2026-12-08): ngưỡng 0,02 chung (đặt cho PDF) loại oan trang web có dấu mà chỉ lẫn vài cụm không dấu (từ khoá SEO, vài bình luận)
# hay từ thật trùng chữ trần ("cua" = con cua, "CO2"); đoạn mất dấu thật ở từ 0,05 trở lên.
PROFILES["fineweb2_vi"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, nodiac_hard=0.05)

# bkai_news (BKAI-01): tin báo đã sạch chữ (đọc tay 30/30), chỉ bỏ khối chân bài ở adapter (vi_corpus/bkai_news/clean.py). Hồ sơ như SEA-PILE (web_checks, lấy hết)
# nhưng min_words=60 (~300 ký tự; 11% bài chỉ có tiêu đề + sapô, chủ dự án duyệt 2026-12-11) và nodiac_hard 0,05 như fineweb2_vi.
PROFILES["bkai_news"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, min_words=60, nodiac_hard=0.05)

# tmnam20_news (TM-01): tin của 8 báo, chữ sạch; rác của trang xử lý ở adapter (vi_corpus/tmnam20_news/clean.py). Hồ sơ như bkai_news: min_words=60 (đo 2026-12-12: ~3,8% bài dưới 60 từ,
# vnexpress 9,8%; phần lớn chỉ có tiêu đề + sapô) và nodiac_hard 0,05 như fineweb2_vi (chủ dự án duyệt min_words 60 ngày 2026-12-12). fuzzy_min_words=320: gộp mờ nhầm các bản tin dựng theo khuôn,
# chỉ khác ngày / số / chuyến bay: vòng 2 có 6/17 cặp là bản tin Bitcoin của laodong (149–155 từ); vòng 3–6 có ~5/51 cặp là bản tin "Đưa N công dân Việt Nam từ X về nước" của baochinhphu (237–316 từ).
# Văn bản dưới 320 từ chỉ bị loại khi trùng y hệt (NS-80); cái giá: vài cặp gần trùng thật ngắn (vd 285 từ) không bị gộp.
PROFILES["tmnam20_news"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, min_words=60, nodiac_hard=0.05, fuzzy_min_words=320)

# ccnews_vi (CCN-01): tin của ~340 báo (CC-NEWS), chữ báo thật; rác của trang bỏ ở adapter bằng khuôn học theo báo (vi_corpus/ccnews/clean.py). Hồ sơ như bkai_news
# (min_words 60, nodiac_hard 0,05). fuzzy_min_words 320 như tmnam20_news: bản tin dựng theo khuôn (giá vàng, kết quả xổ số, tỷ giá) chỉ khác số, dễ gộp nhầm.
PROFILES["ccnews_vi"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, min_words=60, nodiac_hard=0.05)  # fuzzy_min_words KHÔNG đặt (2026-12-18, chủ dự án yêu cầu xử lý bài ngắn lặp): đo 5.707 bài 60-320 từ, 17 cặp MinHash >= 0,8, đọc 16 cặp đều là cùng một tin chép qua các báo, không có tin dựng khuôn bị gộp nhầm

# hplt2_vi (HPLT 2.0 cleaned): web chung như fineweb2_vi nên cùng hồ sơ. min_words để mặc định (bộ cleaned đã bỏ bài rất ngắn).
# junk_min_share 0,05 (đọc mẫu vòng 1): 29 / 32 đoạn math_font_junk có dưới 5% chữ Thái / Ả Rập / Ấn Độ, gồm bài Wikipedia, bài Phật học trích chữ gốc.
PROFILES["hplt2_vi"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, nodiac_hard=0.05, junk_min_share=0.05)

# cbba_toaan (CB-03): bản án cổng congbobanan, chữ đã làm sạch ở adapter (vi_corpus/cbba/clean.py); cùng hồ sơ với anle (khuôn bản án lặp là nội dung, ngưỡng pháp luật nới,
# dedup mờ theo định danh số hiệu + toà + ngày, nên bản trùng với anle cũng bị gộp). Ngưỡng là điểm khởi đầu, chưa kiểm trên dữ liệu thật (vòng 1).
PROFILES["cbba_toaan"] = SourceProfile(min_words=30, cross_line_clean=False, min_alpha=0.35, rep_soft=0.5, rep_hard=0.9,
                                       rep_raw_hard=0.9, digit_soft=0.45, dedup_ident=True, take_all=True)

# medical_vi (bài y tế, 2026-12-16): bài của bệnh viện / nhà thuốc đã bỏ HTML; lỗi riêng xử lý ở adapter (vi_corpus/medical_vi/clean.py). Hồ sơ như web (web_checks, nodiac_hard 0,05)
# nhưng cross_line_clean=False BẮT BUỘC: 42% dòng của bộ là bản lặp nguyên văn của một bài khác (cùng `content`, khác câu hỏi `title`), nên đếm "dòng lặp liên văn bản" trước dedup
# sẽ coi mọi câu của bài lặp là khuôn và xoá hết. min_words mặc định (chưa đổi; đọc tay vòng mẫu quyết định).
PROFILES["medical_vi"] = SourceProfile(web_checks=True, cross_line_clean=False, take_all=True, nodiac_hard=0.05)

# tcvn_qcvn (TV-03): tiêu chuẩn / quy chuẩn kỹ thuật, chữ đã làm sạch ở adapter (vi_corpus/tcvn/clean.py). Nhiều số liệu / bảng rã thành dòng ngắn nên nới digit_soft và giữ
# ô bảng; không web_checks. Ngưỡng là điểm khởi đầu, chưa kiểm trên dữ liệu thật (vòng 1).
PROFILES["tcvn_qcvn"] = SourceProfile(min_words=30, cross_line_clean=False, keep_table_cells=True, digit_soft=0.45, rep_soft=0.5, rep_hard=0.9, rep_raw_hard=0.9, take_all=True,
                                     allowed_langs=("vi", "en"), dedup_ident=True)  # dedup_ident: A1 (14160-1 cam / 14160-2 bưởi không gộp mờ); vi + en: đoạn tiêu chuẩn tiếng Việt chen nhiều thuật ngữ / tên tiếng Anh bị fastText gọi là "en" (vòng 3: lang_not_allowed loại oan)

# hplt3_vi (HPLT 3.0): cùng loại dữ liệu với hplt2_vi nên cùng hồ sơ.
PROFILES["hplt3_vi"] = PROFILES["hplt2_vi"]

# finewiki_vi (WK-02, FineWiki): bài bách khoa đã làm sạch ở adapter (vi_corpus/finewiki/clean.py), không cắt theo trang (bài dài hơn chunk_max_tokens vẫn được cắt, split_long).
# min_words=5: GIỮ bài sơ khai ngắn ("X là một loài bọ cánh cứng trong họ Y.", ~58% số bài dưới 50 token) cho tới khi chủ dự án chốt WK-Q3; ngưỡng mặc định 50 sẽ loại
# phần lớn số bài. Không web_checks (danh sách / bảng là nội dung bách khoa, không phải menu web), không xoá dòng lặp liên văn bản. keep_table_cells: bảng markdown
# (bảng thống kê, khí hậu, danh sách) giữ ô lặp (WK-07). Ngưỡng là điểm khởi đầu, đo trên chạy thử 10.000 bài (WK-08).
# font_checks / garbled_check tắt (WK-08, chạy thử 10.000 bài): không có lỗi font PDF / OCR để dò, còn chữ Ả Rập / Thái / Hán trong bài về văn hoá đó
# (math_font_junk), tên riêng không dấu (lost_diacritics) và tên làng Séc / Hungary ("Převýšov", garbled_font) là nội dung thật.
# fuzzy_min_words=150 (NS-80): đo trên 1/8 kho (159.500 bài), MinHash 0,8 gộp 560 bài thành 167 họ (loại 393 bài); 554/560 bài dưới 100 từ, 25/25 họ đọc tay
# đều là bài KHÁC nhau cùng khuôn (xã Pháp cùng độ cao, dương xỉ cùng người mô tả + năm, đô thị Tây Ban Nha). Bài dưới 150 từ chỉ dedup y hệt / bao hàm;
# bài dài vẫn dedup mờ để bản Wikipedia chép lại trong web crawl bị gộp về bản wiki (ưu tiên 0).
# in_doc_line_clean=False (WK-14, CLEAN 6): bài wiki không có đầu / chân trang; luật dòng ngắn lặp xoá mất năm / tên trong danh sách ("- Linkin Park" x4, "- 1992").
# prose_gate (WK-13): đoạn bảng / danh sách bị band D được chấm lại trên phần văn xuôi (vi_corpus/finewiki/gate.py).
PROFILES["finewiki_vi"] = SourceProfile(take_all=True, min_words=5, cross_line_clean=False, keep_table_cells=True, font_checks=False, garbled_check=False,
                                    fuzzy_min_words=150, in_doc_line_clean=False, prose_gate=True)

# Cơ cấu mặc định khi không chỉ định --mix (tỷ lệ, sẽ được quy về --total).
DEFAULT_MIX: dict[str, int] = {"sea_pile_v2": 30, "sea_lion_pile_v1": 30, "sea_instruct_2602": 15, "stbook": 25}

# Các giá trị rights_status được coi là đã rõ quyền; còn lại ("unknown", ...) bị gắn rights_gate="quarantine".
# Theo R-01 cổng quyền hiện chỉ gắn nhãn (rights_gate="tag"), không loại, không chặn dedup / knowledge unit.
OPEN_RIGHTS = frozenset({"open", "cleared"})

# Thứ tự ưu tiên giữ bản khi trùng giữa các nguồn (R-15: VJOL -> SEA -> stbook -> các dataset khác). Số nhỏ = ưu tiên
# cao. Cùng mức thì xét điểm chất lượng rule (R-19). Thứ tự trong nhóm SEA (v2 / v1) và trong nhóm "các dataset khác"
# chưa chốt (R-15 a, b) nên để cùng mức. Nguồn không có ở đây dùng DEFAULT_PRIORITY.
SOURCE_PRIORITY: dict[str, int] = {"vjol": 0, "sea_pile_v2": 1, "sea_lion_pile_v1": 1, "sea_instruct_2602": 1,
                                   "stbook": 2, "phap_luat": 3, "phap_luat_legacy": 4, "tulieuvankien": 5,  # legacy sau bản hiện tại khi trùng (NS-38)
                                   "finepdfs_edu_vi": 6, "finepdfs_vi": 6,
                                   "finewiki_vi": 0,  # WK-02 (chờ duyệt): bản gốc của các bản Wikipedia chép lại trong web crawl (SEA, FineWeb-2), quyền mở, có page_id truy nguồn
                                   "fineweb2_vi": 7,
                                   "ccnews_vi": 12,  # CCN-01 (Claude chọn theo yêu cầu "tư duy xem hợp lý", chủ dự án chưa duyệt từng số): dưới mọi nguồn ĐÃ GIAO (bkai_news 9, tmnam20_news 10, hplt2_vi 11) nên chạy dedup toàn cục có ccnews_vi không đổi verdict của chúng; trùng với bkai/tmnam20/hplt2 thì giữ bản của nguồn đã giao (ccnews_vi chỉ giữ phần mới)
                                   "bkai_news": 9,
                                   "tmnam20_news": 10,  # TM-01 (chủ dự án duyệt 2026-12-12): dưới bkai_news; trùng thì giữ bản nguồn khác  # BKAI-01 (chủ dự án duyệt 2026-12-11): dưới mọi nguồn đã giao, chừa 8 cho CC-NEWS; trùng thì giữ bản nguồn khác  # NS-06: thấp nhất, trùng bản tự trích thì giữ bản tự trích (thiết kế ghi 4 nhưng 4, 5 đã dùng cho legacy / tulieuvankien)
                                   "hplt2_vi": 11,  # Claude chọn, chờ duyệt: thấp nhất nên không đổi verdict của nguồn đã giao
                                   "cbba_toaan": 14,  # Claude chọn, chờ duyệt (CB-03; đổi 12 -> 14 vì hplt3_vi ở nhánh hplt3_vi và ccnews_vi đều 12, medical_vi 13): thấp nhất, không trùng nguồn nào; trùng với anle thì giữ bản anle (chữ tự trích từ PDF gốc, không có lỗi tách dấu của ViLA); không đổi verdict nguồn đã giao
                                   "medical_vi": 13,  # Claude chọn, chờ duyệt (2026-12-16): dưới cả hplt3_vi (12, nhánh khác) nên không đổi verdict của nguồn nào đã giao; bài y tế trùng web thì giữ bản web (có URL)
                                   "tcvn_qcvn": 16,  # TV-03 Claude chọn, chờ duyệt (NS-122): thấp nhất; phần lớn không trùng nguồn nào; QCVN in kèm Thông tư thì giữ bản phap_luat
                                   "hplt3_vi": 15}  # Claude chọn, chờ duyệt: dưới hplt2_vi nên không đổi verdict của lần chạy hplt2_vi
DEFAULT_PRIORITY = 3

DEFAULT_TOKENIZER = "hf:Qwen/Qwen3-0.6B"  # tokenizer chính thức để đếm KPI và cắt đoạn (D-01, R-35)
DEFAULT_LANG_MODEL = "fasttext:lid.176"  # fastText lid.176.bin (D-02, R-20)


TAKE_ALL = 10**12  # số mẫu "lấy hết" (VS-06): lớn hơn số đoạn của bất kỳ nguồn nào nên stage chunk không lấy mẫu xuống


def parse_shard(text: str | None) -> tuple[int, int] | None:
    """
    Đọc "I/N" (phần thứ I trong N phần, I từ 0) thành (I, N); None hoặc rỗng thì None.

    Raises:
        ValueError: nếu không đúng dạng "I/N" hoặc không thoả 0 <= I < N.
    """
    if not text:
        return None
    try:
        i, n = (int(x) for x in text.split("/"))
    except ValueError as exc:
        raise ValueError(f"shard phải có dạng I/N (vd 0/8), nhận {text!r}") from exc
    if not 0 <= i < n:
        raise ValueError(f"shard {text!r}: cần 0 <= I < N")
    return i, n


def scale_mix(weights: dict[str, int], total: int) -> dict[str, int]:
    """
    Quy các trọng số về số mẫu nguyên có tổng đúng bằng `total` (phương pháp phần dư lớn nhất).

    Raises:
        ValueError: nếu tổng trọng số bằng 0.
    """
    s = sum(weights.values())
    if s <= 0:
        raise ValueError("Tổng trọng số cơ cấu mẫu phải > 0")
    raw = {k: total * v / s for k, v in weights.items()}
    out = {k: int(x) for k, x in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: total - sum(out.values())]:
        out[k] += 1
    return out


@dataclass(frozen=True)
class RunConfig:
    """
    Tham số của một lần chạy pipeline.

    Attributes:
        mix:                  Số mẫu cần lấy từ mỗi nguồn (nguồn chunked: số đoạn sau khi cắt).
        seed:                 Hạt giống ngẫu nhiên; cùng seed + cùng dữ liệu thì cùng mẫu.
        rows_per_file:        Số dòng lấy từ mỗi file khi lấy mẫu nguồn SEA (để mẫu trải đều trên nhiều file).
        tokenizer:            Bộ đếm token (vi_corpus.pipeline.tokens): "hf:<repo>", "tiktoken:<enc>" hoặc "words".
        compare_tokenizers:   Các tokenizer khác chỉ để so tổng token của phần giữ lại trong báo cáo (không đổi cách cắt).
        chunk_target_tokens:  Số token mục tiêu của một đoạn (D-10).
        chunk_max_tokens:     Số token tối đa của một đoạn.
        chunk_min_tokens:     Đoạn cuối ngắn hơn mức này thì gộp vào đoạn trước (nếu không vượt chunk_max_tokens).
        line_short_words:     Dòng ít hơn số từ này là "dòng ngắn" (D-04 mục A).
        line_repeat_min:      Dòng ngắn lặp từ số lần này trở lên trong một văn bản thì chỉ giữ lần đầu.
        cross_line_min_docs:  D-04 mục C: dòng xuất hiện ở ít nhất max(số này, cross_line_min_frac x số văn bản) văn bản
                              của cùng nguồn web thì bị xoá.
        cross_line_min_frac:  Xem cross_line_min_docs.
        lang_model:           Bộ nhận diện ngôn ngữ: "fasttext:lid.176" (tự tải), "fasttext:<đường dẫn .bin>" hoặc
                              "heuristic" (đếm chữ có dấu + stopword, không cần mô hình).
        lang_max_segments:    Số đoạn văn tối đa đưa vào bộ nhận diện mỗi văn bản (rải đều), để giữ chi phí cố định.
        keep_bands:           Các band chất lượng được giữ lại trong clean corpus.
        rights_gate:          "tag" chỉ gắn nhãn quarantine (mặc định, R-01); "enforce" thì loại luôn (dùng lúc phát hành).
        fuzzy_threshold:      Ngưỡng Jaccard (ước lượng từ MinHash) để coi hai văn bản là gần trùng (R-34: giữ cấu hình A).
        source_priority:      Mức ưu tiên giữ bản khi trùng giữa nguồn (xem SOURCE_PRIORITY).
        ident_thresholds:     (cùng số hiệu + năm + ngày, cùng số hiệu + năm nhưng lệch ngày, khác số hiệu hoặc năm): ngưỡng Jaccard gộp mờ của hai văn bản đều thuộc nguồn có
                              SourceProfile.dedup_ident (V-33); cặp có văn bản ngoài các nguồn đó vẫn dùng fuzzy_threshold.
        ident_contained_frac: Ngưỡng bao hàm L1 riêng cho cặp văn bản cùng số hiệu + năm + ngày (V-33): bản site cụt chỉ khớp một phần đoạn với bản legacy đầy đủ vì đoạn bìa khác
                              định dạng, nên 0,8 chung bỏ sót; cùng ident thì 0,5 vẫn là bằng chứng mạnh.
        contained_frac:       L1 (D-03, G-05 bước 3): văn bản có >= tỉ lệ này số đoạn văn dài nằm trong một văn bản lớn
                              hơn thì bị coi là trùng bao hàm (dup_kind "contained").
        contained_min_paras:  Chỉ xét bao hàm cho văn bản có ít nhất chừng này đoạn văn dài.
        para_min_words:       Đoạn văn (ngăn bởi dòng trống) có ít nhất chừng này từ mới được băm cho L1.
        dedup_index:          Ghi kho dấu vân tay dedup vòng 1 (D-09) vào <data_root>/state/dedup_index/<nguồn>/.
        embed_spec:           Bộ nhúng cho bản đồ embedding: "hf:<model_id>", "tfidf" (CPU, không cần mô hình) hoặc None để
                              bỏ qua embed / reduce / bản đồ.
        embed_prompt:         Tiền tố gắn trước văn bản khi nhúng (E5 cần "passage: ").
        embed_batch_size:     Số văn bản mỗi lần chạy mô hình nhúng.
        embed_max_seq:        Số token tối đa khi nhúng.
        embed_device:         Thiết bị nhúng: "auto" (GPU nếu có, không thì CPU kèm cảnh báo), "cuda" (không có GPU thì dừng với lỗi, J-22 (8)) hoặc "cpu".
        embed_scope:          "all" nhúng mọi bản ghi (bản đồ thấy cả bản bị loại, dùng cho chạy mẫu); "kept" chỉ nhúng phần
                              còn sống sau lọc rẻ (R-05, dùng khi chạy lớn).
        prefer_gpu:           Giảm chiều bằng cuML (GPU) nếu cài; không thì scikit-learn / umap-learn trên CPU.
        cluster_space:        Không gian gom cụm HDBSCAN (R-28): "raw" = embedding gốc, "pca50" / "umap10" = giảm chiều
                              trung gian khi raw quá chậm. Không bao giờ gom trên toạ độ 2D.
        hdbscan_min_cluster_size: None = mặc định ViLA max(2, min(20, n // 10)) (R-29).
        hdbscan_min_samples:  None = để HDBSCAN tự đặt; chỉ truyền khi đặt rõ (R-29).
        benchmarks_dir:       Thư mục tập benchmark cho quét rò rỉ 13-gram; rỗng / không có = danh sách rỗng (R-16).
        syllables:            File tập âm tiết (processed/ocr_bakeoff/syllables.json) cho các chỉ số cần từ điển ở stage quality: chữ đảo
                              ngược (reversed_text) và từ lạ (odd_words). None = bỏ các chỉ số này.
        unaccented:           File danh sách từ không dấu (processed/ocr_bakeoff/unaccented.json, sinh bằng scripts/build_unaccented.py, J-25 A) cho mã lost_diacritics;
                              None = danh sách tối thiểu trong vi_corpus.common.garbled.
        perplexity_model:     Mô hình chấm perplexity cho các nguồn bật SourceProfile.perplexity (J-25 D3), vd "Qwen/Qwen3-0.6B"; None = tắt (không GPU).
        perplexity_device:    "cuda" | "cpu" | "auto" cho mô hình trên.
        hyphen_lm_model:      Mô hình chọn cách đọc cho chỗ "ph-ơng" mơ hồ khi ingest VJOL (J-57), vd "Qwen/Qwen3-0.6B"; None = chỉ dùng bằng chứng dấu thanh cả bài (không GPU).
        hyphen_lm_device:     "cuda" | "cpu" | "auto" cho mô hình trên.
        shard:                (I, N): chỉ đọc các PDF có sha256 thuộc phần I trong N phần (băm ổn định) của nguồn sách VJOL / VISTA (VS-06), để chạy cả kho thành N lần chạy
                              nhỏ vừa RAM; dedup vòng 2 (scripts/dedup_global.py) gộp các phần. None = đọc hết.
        ids_file:             File danh sách ID (mỗi dòng `<nguồn>:<id>`) để lấy ĐÚNG các văn bản đó thay cho lấy mẫu ngẫu nhiên; chỉ nguồn phap_luat / phap_luat_legacy (V-33). None = lấy mẫu.
        global_verdict:       Đường dẫn verdict.parquet của dedup vòng 2 (D-09); có thì áp vào trước khi ghi clean.parquet (và knowledge unit nếu bật).
        build_knowledge:      True (mặc định) = finalize sinh thêm knowledge_units.parquet + cpt_segments.parquet; False = chỉ ghi clean.parquet, audit, report
                              (quy tắc 2026-12-04: chỉ chạy tới xong dedup, sau này tới xong bước content; không sinh segment CPT).
        content_keywords:     File JSON danh sách cụm từ + ngưỡng của stage content (vi_corpus.pipeline.content); None = mặc định.
        profiles:             Hồ sơ theo nguồn.
    """

    mix: dict[str, int]
    seed: int = 42
    rows_per_file: int = 250
    tokenizer: str = DEFAULT_TOKENIZER
    compare_tokenizers: tuple[str, ...] = ()
    chunk_target_tokens: int = 1024
    chunk_max_tokens: int = 2048
    chunk_min_tokens: int = 256
    line_short_words: int = 10
    line_repeat_min: int = 3
    cross_line_min_docs: int = 20
    cross_line_min_frac: float = 0.0001
    lang_model: str = DEFAULT_LANG_MODEL
    lang_max_segments: int = 50
    keep_bands: tuple[str, ...] = ("A", "B", "C")
    rights_gate: str = "tag"
    fuzzy_threshold: float = 0.8
    ident_thresholds: tuple[float, float, float] = (0.7, 0.85, 0.99)
    ident_contained_frac: float = 0.5
    source_priority: dict[str, int] = field(default_factory=lambda: dict(SOURCE_PRIORITY))
    contained_frac: float = 0.8
    contained_min_paras: int = 3
    para_min_words: int = 20
    dedup_index: bool = True
    drop_intermediate: bool = False  # xoá file stage trước (01..04) ngay khi stage sau ghi xong; chạy lại stage cũ thì tính lại từ ingest
    embed_spec: str | None = "hf:intfloat/multilingual-e5-base"
    embed_prompt: str = "passage: "
    embed_batch_size: int = 64
    embed_max_seq: int = 512
    embed_scope: str = "all"
    embed_device: str = "auto"
    prefer_gpu: bool = True
    cluster_space: str = "raw"
    hdbscan_min_cluster_size: int | None = None
    hdbscan_min_samples: int | None = None
    benchmarks_dir: str | None = "configs/benchmarks"
    shard: tuple[int, int] | None = None
    ids_file: str | None = None
    global_verdict: str | None = None
    build_knowledge: bool = True
    content_keywords: str | None = None  # danh sách cụm từ của stage content (None = configs/content/keywords.json, NS-55)
    syllables: str | None = None
    unaccented: str | None = None
    perplexity_model: str | None = None
    perplexity_device: str = "cuda"
    hyphen_lm_model: str | None = None
    hyphen_lm_device: str = "cuda"
    profiles: dict[str, SourceProfile] = field(default_factory=lambda: dict(PROFILES))

    def profile(self, source_key: str) -> SourceProfile:
        """Hồ sơ của một nguồn; nguồn lạ dùng hồ sơ mặc định."""
        return self.profiles.get(source_key, SourceProfile())

    def priority(self, source_key: str) -> int:
        """Mức ưu tiên giữ bản khi trùng của một nguồn (số nhỏ = ưu tiên cao)."""
        return self.source_priority.get(source_key, DEFAULT_PRIORITY)

    def to_dict(self) -> dict:
        """Dạng dict (JSON được) để ghi vào manifest."""
        return asdict(self)

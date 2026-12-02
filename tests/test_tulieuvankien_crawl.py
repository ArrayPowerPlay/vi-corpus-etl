"""
Test không cần mạng cho `vi_corpus/tulieuvankien/` (TL-06): parse cấu hình module, bảng văn bản, sách, widget hỗn hợp,
kiểm đầu file, token bucket + backoff 429 (tái dùng vbpl), resume sau khi mất file, dựng index.
"""

import base64
import gzip
import json
import random

from vi_corpus.tulieuvankien import listing as ls
from vi_corpus.tulieuvankien.client import Resp, SiteClient
from vi_corpus.tulieuvankien.crawler import build_index, crawl_file, crawl_html, crawl_list_page, valid_file
from vi_corpus.tulieuvankien.manifest import Manifest, is_pending, load_latest
from vi_corpus.tulieuvankien.storage import TlvkPaths, absolute, file_ext, normalize_path, url_key

CFG = {"type": "Article.Document", "itemsPerPage": "30", "totalItems": 62, "categoryId": 102000092, "index": 6,
       "path": "x", "hideCode": "1"}


def category_html(cfg: dict = CFG, total: int = 62) -> str:
    """Trang chuyên mục giả: một module `Content.Listing` nhúng cấu hình base64."""
    b = base64.b64encode(json.dumps(cfg).encode()).decode()
    return (f"<script>VHV.App.add(JSON.parse(decode64('{b}')),"
            '{"module":"Content.Listing","page":"documentList","id":"20"}, {totalItems: ' + str(total) + "});</script>")


ROW = ('<tr> <td class="text-center">1</td> <td>{code}</td> <td><a href="/he-thong-van-ban/van-ban-cua-dang/{slug}.html'
       '?categoryId=1"><p>Về <b>việc</b> A &amp; B</p></a></td> <td>01/02/2025</td> <td>03/02/2025</td>'
       ' <td><div><a class="download-files" href="{f1}"><span></span></a><a href="{f2}"></a></div></td> </tr>')


def table(n: int, start: int = 0) -> str:
    """Bảng văn bản giả `n` dòng (dòng đầu là tiêu đề `th`, không có `td`)."""
    head = "<table><thead><tr><th>STT</th><th>Số hiệu</th></tr></thead><tbody>"
    rows = "".join(ROW.format(code=f"{i}-QĐ/TW", slug=f"vb-{i}", f1=f"/upload/3000006/a{i}.pdf",
                              f2=f"/upload/3000006/a{i}.docx?x=1&amp;y=2") for i in range(start, start + n))
    return head + rows + "</tbody></table>"


class FakeClient:
    """Thay `SiteClient`: trả bản ghi theo bảng `url -> (mã, thân)`, đếm số lần gọi."""

    def __init__(self, table_: dict[str, tuple[int, bytes]]):
        """`table_` ánh xạ URL đầy đủ sang (mã, thân)."""
        self.t, self.calls = table_, []

    def get(self, url: str) -> Resp:
        """GET giả."""
        self.calls.append(("GET", url))
        s, b = self.t.get(url, (404, b""))
        return Resp(s, b)

    def post(self, url: str, data: dict) -> Resp:
        """POST giả: trả `t[url]` và ghi lại `pageNo`."""
        self.calls.append(("POST", url, data.get("pageNo")))
        s, b = self.t.get(url, (404, b""))
        return Resp(s, b)


def test_parse_modules_and_form():
    """Đọc cấu hình base64, tổng số mục từ `totalItems:`, số trang; form redraw bỏ `totalItems/index/path`."""
    mods = ls.parse_modules(category_html())
    assert len(mods) == 1
    m = mods[0]
    assert (m.id, m.page, m.total, m.type, m.per_page, m.n_pages) == ("20", "documentList", 62, "Article.Document", 30, 3)
    form = ls.redraw_form(m, 2)
    assert form["pageNo"] == 2 and "totalItems" not in form and "index" not in form and "path" not in form
    assert form["categoryId"] == 102000092
    assert ls.redraw_url(m).startswith("/?module=Content.Listing&moduleId=20&cmd=redraw")
    assert ls.pick_module(mods, "*") is m and ls.pick_module(mods, "Article.Book") is None
    assert ls.parse_modules("không có module nào") == []
    assert ls.parse_modules("decode64('@@@')),{\"module\":\"Content.Listing\",\"page\":\"p\",\"id\":\"1\"") == []


def test_parse_doc_rows():
    """Bảng văn bản: số hiệu, tiêu đề đã bỏ thẻ + giải mã thực thể, URL bỏ query, tệp giải mã `&amp;`, bỏ dòng tiêu đề."""
    rows = ls.parse_doc_rows(table(2))
    assert len(rows) == 2
    r = rows[0]
    assert r["so_hieu"] == "0-QĐ/TW" and r["title"] == "Về việc A & B"
    assert r["url"] == "/he-thong-van-ban/van-ban-cua-dang/vb-0.html"
    assert r["issue_date"] == "01/02/2025" and r["eff_date"] == "03/02/2025"
    assert r["file_urls"] == ["/upload/3000006/a0.pdf", "/upload/3000006/a0.docx?x=1&y=2"]


def test_parse_books_and_mixed():
    """Sách: link `/book/` bỏ query, không trùng; PDF duy nhất; widget hỗn hợp bỏ `/upload`, `javascript:`; phân nhóm."""
    html = ('<a href="/van-kien/book/vk/tap-1-15?categoryId=1">x</a><a href="/van-kien/book/vk/tap-1-15?categoryId=1">y</a>'
            '<a href="/van-kien/book/vk/tap-2-16">z</a>')
    assert ls.parse_book_links(html) == ["/van-kien/book/vk/tap-1-15", "/van-kien/book/vk/tap-2-16"]
    detail = '<a href="/upload/3000006/2025/A_1.pdf">a</a> <iframe src="/viewer?file=/upload/3000006/2025/A_1.pdf"> /upload/b.PDF'
    assert ls.parse_book_files(detail) == ["/upload/3000006/2025/A_1.pdf", "/upload/b.PDF"]
    mixed = ('<a href="/bai-1.html"><img></a><a href="/bai-1.html"> Tiêu đề 1 </a><a href="/upload/x.pdf">p</a>'
             '<a href="javascript:void(0)">j</a><a href="https://tulieuvankien.dangcongsan.vn/bai-2.html?x=1">Hai</a>')
    assert ls.parse_mixed_links(mixed) == [("/bai-1.html", "Tiêu đề 1"), ("/bai-2.html", "Hai")]
    assert ls.nhom_of("/he-thong-van-ban/van-ban-cua-dang/a.html") == "doc"
    assert ls.nhom_of("/van-kien-tu-lieu-ve-dang/book/lich-su/a-1") == "book"
    assert ls.nhom_of("/lanh-dao-dang-nha-nuoc/tong-bi-thu/a.html") == "bio"
    assert ls.nhom_of("/chu-chuong-chinh-sach-moi/a.html") == "news"


def test_paths_and_urls():
    """Chuẩn hoá đường dẫn, mã hoá URL tệp có dấu / khoảng trắng, đuôi file, khoá ổn định."""
    assert normalize_path("https://tulieuvankien.dangcongsan.vn/a/b.html?categoryId=1#x") == "/a/b.html"
    u = absolute("/upload/NQ_qđinh nvu%20x.pdf")
    assert " " not in u and "%20x.pdf" in u and u.startswith("https://tulieuvankien.dangcongsan.vn/upload/")
    assert file_ext("/upload/a.PDF") == ".pdf" and file_ext("/upload/a.docx?x=1") == ".docx" and file_ext("/u/a") == ".bin"
    assert url_key("/a") == url_key("/a") and url_key("/a") != url_key("/b")


def test_valid_file():
    """Đầu file phải khớp đuôi; trang HTML lỗi trả 200 bị loại; thân rỗng bị loại."""
    assert valid_file(".pdf", b"%PDF-1.7\n...") and not valid_file(".pdf", b"<html><body>loi</body></html>")
    assert not valid_file(".pdf", b"") and not valid_file(".pdf", b"abc")
    assert valid_file(".doc", b"\xd0\xcf\x11\xe0xxxx") and valid_file(".docx", b"PK\x03\x04") and not valid_file(".docx", b"zzzz")


def test_client_backoff_and_waf():
    """429 → ngủ rồi thử lại tới khi 200; POST đi qua cùng vòng thử lại (tái dùng `GatewayClient`)."""
    seq = iter([(429, b""), (429, b""), (200, b"ok")])
    slept = []
    c = SiteClient(rps=1000, sleep=slept.append, rng=random.Random(1), http_get=lambda url: next(seq))
    r = c.post("https://x/y", {"a": 1})
    assert r.status == 200 and r.body == b"ok" and r.attempts == 3 and c.n_429 == 2
    assert getattr(c._local, "payload", None) is None  # payload được dọn sau khi POST
    assert len(slept) >= 2 and slept[0] >= 2.0


def test_crawl_file_ok_bad_and_resume(tmp_path):
    """Tải PDF: ghi nguyên byte; HTML giả 200 → bad_content (không ghi); 404 → not_found; mất file → is_pending."""
    paths = TlvkPaths.for_root(tmp_path)
    good, bad, miss = "/upload/a.pdf", "/upload/b.pdf", "/upload/c.pdf"
    fc = FakeClient({absolute(good): (200, b"%PDF-1.4 abc"), absolute(bad): (200, b"<html>x</html>" * 5)})
    r1, r2, r3 = (crawl_file(fc, paths, p) for p in (good, bad, miss))
    assert (r1["status"], r2["status"], r3["status"]) == ("ok", "bad_content", "not_found")
    dest = paths.data_file(url_key(good), ".pdf")
    assert dest.read_bytes() == b"%PDF-1.4 abc" and r1["size"] == 12
    assert not paths.data_file(url_key(bad), ".pdf").exists()
    m = Manifest(paths.manifest)
    for r in (r1, r2, r3):
        m.append(r)
    m.close()
    latest = load_latest(paths.manifest)
    assert not is_pending(latest, "file", url_key(good), False, dest)
    assert is_pending(latest, "file", url_key(bad), True) and not is_pending(latest, "file", url_key(bad), False)
    assert not is_pending(latest, "file", url_key(miss), True)  # 404 là kết quả cuối
    dest.unlink()
    assert is_pending(latest, "file", url_key(good), False, dest)  # file mất → làm lại
    dest.write_bytes(b"%PDF-xx")  # sai kích thước
    assert is_pending(latest, "file", url_key(good), False, dest)


def test_list_page_and_index(tmp_path):
    """Redraw: đếm dòng, `short_page` khi thiếu dòng, lưu HTML gốc; index gộp bảng + sách + tin, bỏ trùng theo URL."""
    paths = TlvkPaths.for_root(tmp_path)
    mod = ls.parse_modules(category_html())[0]
    url = absolute(ls.redraw_url(mod))
    fc = FakeClient({url: (200, table(30).encode())})
    ok = crawl_list_page(fc, paths, "dang", mod, 1)
    assert ok["status"] == "ok" and ok["n"] == 30 == ok["expect"]
    fc.t[url] = (200, table(10).encode())
    short = crawl_list_page(fc, paths, "dang", mod, 3)  # trang 3 chỉ cần 2 dòng; 10 > 2 nên vẫn ok
    assert short["status"] == "ok" and short["expect"] == 2
    fc.t[url] = (200, table(1).encode())
    assert crawl_list_page(fc, paths, "dang", mod, 2)["status"] == "short_page"  # kỳ vọng 30, có 1
    fc.t[url] = (200, b"<div>trong</div>")
    assert crawl_list_page(fc, paths, "dang", mod, 2)["status"] == "bad_page"
    assert gzip.decompress(paths.list_page("dang", 1).read_bytes()).startswith(b"<table>")
    # thêm 1 trang sách + 1 trang hỗn hợp rồi dựng index
    book_html = '<a href="/van-kien/book/vk/tap-1-15?categoryId=1">x</a>'
    mixed_html = ('<a href="/chu-chuong/tin-1.html">Tin 1</a><a href="/van-kien/book/vk/tap-1-15">s</a>'
                  '<a href="/bo-chinh-tri-ban-bi-thu-ban-chap-hanh-trung-uong/x/ong-a.html">Ông A</a>'
                  '<a href="/he-thong-van-ban/van-ban-cua-dang/vb-0.html">dup</a>'
                  '<a href="/he-thong-van-ban/van-ban-cua-dang/vb-lạ.html">chỉ có ở hỗn hợp</a>')
    from vi_corpus.tulieuvankien.storage import write_bytes_atomic
    write_bytes_atomic(paths.list_page("vkdtt", 1), gzip.compress(book_html.encode()))
    write_bytes_atomic(paths.list_page("mixed", 1), gzip.compress(mixed_html.encode()))
    latest = {("book", url_key("/van-kien/book/vk/tap-1-15")): {"file_urls": ["/upload/s.pdf"]}}
    counts = build_index(paths, latest)
    assert counts["dang"] == 30 and counts["books"] == 1 and counts["news"] == 1 and counts["bio"] == 1
    assert counts["doc_extra"] == 1  # vb-lạ không có ở bảng; vb-0 trùng URL với bảng nên bị bỏ
    recs = [json.loads(line) for line in paths.index.read_text().splitlines()]
    book = next(r for r in recs if r["nhom"] == "books")
    assert book["file_urls"] == ["/upload/s.pdf"]
    vb0 = [r for r in recs if r["url"].endswith("/vb-0.html")]
    assert len(vb0) == 1 and vb0[0]["nhom"] == "dang" and len(vb0[0]["file_urls"]) == 2


def test_index_merges_duplicate_rows_files(tmp_path):
    """Hai dòng bảng cùng URL chi tiết nhưng tệp khác nhau: index giữ hợp các tệp (không mất tệp)."""
    from vi_corpus.tulieuvankien.storage import write_bytes_atomic
    paths = TlvkPaths.for_root(tmp_path)
    page = table(1) + table(1).replace("a0.pdf", "b0.pdf").replace("a0.docx?x=1&amp;y=2", "c0.pdf")
    write_bytes_atomic(paths.list_page("qppl", 1), gzip.compress(page.encode()))
    build_index(paths, {})
    rec = [json.loads(line) for line in paths.index.read_text().splitlines()]
    assert len(rec) == 1 and set(rec[0]["file_urls"]) == {"/upload/3000006/a0.pdf", "/upload/3000006/a0.docx?x=1&y=2",
                                                           "/upload/3000006/b0.pdf", "/upload/3000006/c0.pdf"}


def test_crawl_html_book_no_pdf(tmp_path):
    """Trang chi tiết sách: lưu HTML, rút `file_urls`; không có PDF → `no_pdf`; trang quá ngắn → bad_content."""
    paths = TlvkPaths.for_root(tmp_path)
    page = "<html>" + "x" * 2000 + '<a href="/upload/s.pdf">p</a></html>'
    fc = FakeClient({absolute("/b/1"): (200, page.encode()), absolute("/b/2"): (200, ("<html>" + "y" * 2000).encode()),
                     absolute("/b/3"): (200, b"<html>ngan</html>")})
    r1, r2, r3 = (crawl_html(fc, paths, "book", p) for p in ("/b/1", "/b/2", "/b/3"))
    assert (r1["status"], r2["status"], r3["status"]) == ("ok", "no_pdf", "bad_content")
    assert r1["file_urls"] == ["/upload/s.pdf"] and paths.html_file(url_key("/b/1")).exists()

"""
Test cho crawler `vbpl` (V-09), không cần mạng: parser sitemap 5 dạng ID, parser RSC, token bucket, backoff,
chốt chặn WAF, ghi nguyên byte, chạy tiếp sau khi bị ngắt, hợp đồng gateway và chạy thử toàn bộ qua `cli.main`.
"""

import gzip
import json
import random

import pytest

from vi_corpus.vbpl import cli
from vi_corpus.vbpl import client as cl
from vi_corpus.vbpl import sitemap as sm
from vi_corpus.vbpl.crawler import (check_contract, check_ssr, crawl_doc, crawl_pdf, crawl_ssr, is_pending,
                                    run_pool, verify_contract, ContractError)
from vi_corpus.vbpl.manifest import Manifest, load_latest
from vi_corpus.vbpl.ssr import flight_rows, parse_ssr
from vi_corpus.vbpl.storage import VbplPaths, safe_filename, shard

UUID = "d666a420-e7af-11f1-9200-7f7a9d8be5c8"


def _xml(urls: list[tuple[str, str]]) -> str:
    """Sitemap giả từ danh sách (đoạn cuối URL, lastmod)."""
    body = "".join(f"<url><loc>https://vbpl.vn/van-ban/chi-tiet/{u}</loc><lastmod>{d}</lastmod></url>" for u, d in urls)
    return f'<?xml version="1.0"?><urlset xmlns="x">{body}</urlset>'


def _doc_json(doc_id: str, html: str = "<p>Nội dung</p>", has_pdf: bool = False) -> bytes:
    """JSON gateway giả, đủ các trường của hợp đồng."""
    data = {"id": doc_id, "docType": {"code": "TT"}, "docGroup": "VBQPPL", "docNum": "1/2020", "title": "T",
            "issueDate": "2020-01-02T00:00:00", "lang": "vi", "documentContent": {"id": doc_id, "content": html},
            "hasContent": bool(html), "hasOriginalPdf": has_pdf, "documentContentFileName": "VanBanGoc 1.pdf"}
    return json.dumps({"success": True, "statusCode": 200, "data": data}, ensure_ascii=False).encode("utf-8")


NOT_FOUND = json.dumps({"success": "false", "httpStatus": "400",
                        "messageCode": "invalid.document.entity.not.found"}).encode()


class FakeClock:
    """Đồng hồ giả: `sleep` chỉ cộng giờ, ghi lại các lần ngủ."""

    def __init__(self):
        """Bắt đầu ở 0 giây."""
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        """Giờ hiện tại."""
        return self.t

    def sleep(self, s: float) -> None:
        """Ngủ giả."""
        self.sleeps.append(s)
        self.t += s


def make_client(responses, clock: FakeClock | None = None, **kw) -> cl.GatewayClient:
    """GatewayClient không mạng: `responses(url)` trả (mã, thân) hoặc ném ngoại lệ."""
    clock = clock or FakeClock()
    return cl.GatewayClient(rps=kw.pop("rps", 8), clock=clock.now, sleep=clock.sleep, rng=random.Random(1),
                            http_get=responses, **kw)


# --- sitemap --------------------------------------------------------------------------------------------------------

def test_sitemap_nhan_du_5_dang_id_va_url_khong_slug():
    """Cả 5 dạng ID (số, UUID, vbpqta_, hhtquyetdinh_, vbpqdinhchinh_) và URL không slug đều được nhận (bài học 11%)."""
    xml = _xml([("thong-tu-so-1--23658", "2026-11-19"), (f"van-ban-moi--{UUID}", "2026-11-24"),
                ("english-title--vbpqta_11147", "2026-01-01"), ("quyet-dinh--hhtquyetdinh_766", "2026-01-01"),
                ("nghi-dinh--vbpqdinhchinh_74", "2026-01-01"), ("140985", "2026-02-02")])
    items = sm.parse_sitemap(xml, 13)
    assert [i["id"] for i in items] == ["23658", UUID, "vbpqta_11147", "hhtquyetdinh_766", "vbpqdinhchinh_74", "140985"]
    assert [sm.id_kind(i["id"]) for i in items] == ["numeric", "uuid", "vbpqta_*", "hhtquyetdinh_*", "vbpqdinhchinh_*",
                                                    "numeric"]
    assert items[0]["slug"] == "thong-tu-so-1" and items[-1]["slug"] == ""
    assert items[0]["scope"] == "dia_phuong" and sm.parse_sitemap(xml, 2)[0]["scope"] == "trung_uong"


def test_sitemap_slug_co_dau_gach_kep_van_lay_dung_id():
    """`rpartition("--")`: slug chứa `--` thì ID vẫn là đoạn sau cùng."""
    (item,) = sm.parse_sitemap(_xml([("a--b--c--999", "")]), 1)
    assert item["id"] == "999" and item["slug"] == "a--b--c"


def test_download_snapshot_va_load_entries(tmp_path):
    """Đủ 36 file thì đổi tên thành thư mục ngày; thiếu một file thì không để lại bản chụp dở; ID trùng bị bỏ."""
    def get_ok(url):
        i = int(url.rsplit("/", 1)[1].split(".")[0])
        return 200, _xml([(f"x--{i}", "2026-01-01")] + ([("x--1", "")] if i == 2 else [])).encode()

    snap = sm.download_snapshot(tmp_path, get_ok)
    assert sm.latest_snapshot(tmp_path) == snap
    entries = sm.load_entries(snap)
    assert [e["id"] for e in entries] == [str(i) for i in range(1, 37)]  # "1" lặp ở file 2 đã bị bỏ
    with pytest.raises(FileExistsError):
        sm.download_snapshot(tmp_path, get_ok)

    other = tmp_path / "b"
    with pytest.raises(RuntimeError):
        sm.download_snapshot(other, lambda u: (500, b"") if u.endswith("/5.xml") else get_ok(u))
    assert sm.snapshot_dirs(other) == []  # `.tmp` không được tính là bản chụp


# --- SSR / RSC ------------------------------------------------------------------------------------------------------

def _flight(text_row: str, doc_json: str) -> str:
    """Trang HTML giả có luồng RSC: dòng `a:` là initialDoc tham chiếu `$b`, dòng `b:T<hex>,` là toàn văn."""
    n = len(text_row.encode("utf-8"))
    stream = f'a:{{"initialDoc":{doc_json}}}\nb:T{n:x},{text_row}c:["x"]\n'
    return f'<script>self.__next_f.push([1,{json.dumps(stream)}])</script>'


def test_rsc_doc_dong_text_theo_byte_utf8():
    """Dòng `T<hex>,` dài theo byte (tiếng Việt nhiều byte) và dính liền dòng sau: vẫn tách đúng."""
    text = "<p>Điều 1. Phạm vi điều chỉnh — ăn ở đâu</p>"
    rows = flight_rows(f"b:T{len(text.encode('utf-8')):x},{text}c:[1]\n")
    assert rows["b"] == text and rows["c"] == "[1]"


def test_parse_ssr_thay_tham_chieu_va_null():
    """`documentContent.content = "$b"` được thay bằng toàn văn; `initialDoc: null` trả None."""
    page = _flight("<p>Nội dung văn bản</p>", '{"id":"1","documentContent":{"content":"$b"}}')
    doc = parse_ssr(page)
    assert doc["documentContent"]["content"] == "<p>Nội dung văn bản</p>"
    assert parse_ssr(_flight("x", "null")) is None
    assert parse_ssr("<html>không có luồng</html>") is None


# --- client ---------------------------------------------------------------------------------------------------------

def test_token_bucket_cach_deu_va_giam_nua_toc_do():
    """8 req/s = 0,125 giây một khe; sau `slow_down` còn 4 req/s."""
    clock = FakeClock()
    b = cl.TokenBucket(8, clock.now, clock.sleep)
    for _ in range(5):
        b.acquire()
    assert clock.t == pytest.approx(4 * 0.125)
    b.slow_down(300)
    assert b.current_rate() == 4
    t0 = clock.t
    b.acquire()
    b.acquire()
    assert clock.t - t0 >= 0.25 - 1e-9


def test_backoff_429_tang_gap_doi_toi_60_giay_va_giam_toc_do():
    """429 liên tục: ngủ 2, 4, 8, 16, 32, 60, 60, 60 giây (có jitter ≤ 25%) rồi trả `rate_limited`."""
    clock = FakeClock()
    c = make_client(lambda u: (429, b""), clock)
    r = c.get("https://x/doc/1")
    assert r.status == 429 and r.attempts == cl.MAX_429 + 1
    waits = [s for s in clock.sleeps if s >= 2]
    assert len(waits) == cl.MAX_429
    for got, base in zip(waits, [2, 4, 8, 16, 32, 60, 60, 60]):
        assert base <= got <= base * 1.25 + 1e-9
    assert c.bucket.current_rate() == 4


def test_5xx_thu_lai_2_10_60_roi_tra_loi():
    """500 liên tục: thử lại sau 2 / 10 / 60 giây (4 lần gọi) rồi trả mã 500; sau đó thành công thì dừng sớm."""
    clock = FakeClock()
    c = make_client(lambda u: (500, b"x"), clock)
    r = c.get("https://x/1")
    assert r.status == 500 and r.attempts == 4
    long_sleeps = [s for s in clock.sleeps if s >= 2]
    assert [round(s / b) for s, b in zip(long_sleeps, (2, 10, 60))] == [1, 1, 1]

    calls = iter([(500, b""), (200, b"ok")])
    r = make_client(lambda u: next(calls)).get("https://x/1")
    assert r.status == 200 and r.attempts == 2


def test_loi_mang_duoc_xu_ly_nhu_5xx():
    """Ngoại lệ mạng: thử lại, hết lần thì trả status 0 kèm lỗi."""
    def boom(url):
        raise ConnectionError("đứt mạng")

    r = make_client(boom).get("https://x/1")
    assert r.status == 0 and "ConnectionError" in r.error and r.attempts == 4


def test_waf_guard_dung_khi_403_vuot_2_phan_tram():
    """Cửa sổ 100 request: 2 lần 403 còn được, lần thứ 3 thì dừng; 10 lần liên tiếp thì dừng ngay."""
    g = cl.WafGuard()
    g.record(403)
    g.record(403)
    for _ in range(97):
        g.record(200)
    with pytest.raises(cl.WafBlocked):
        g.record(403)
    with pytest.raises(cl.WafBlocked):  # đã dừng thì mọi lần ghi sau đều ném
        g.record(200)
    g2 = cl.WafGuard()
    for _ in range(9):
        g2.record(403)
    with pytest.raises(cl.WafBlocked):
        g2.record(403)


def test_403_khong_thu_lai():
    """403 trả ngay, không retry (chỉ guard theo dõi)."""
    n = []
    c = make_client(lambda u: (n.append(1), (403, b"blocked"))[1])
    assert c.get("https://x/1").status == 403 and len(n) == 1


# --- crawl_doc / manifest / resume ----------------------------------------------------------------------------------

def test_crawl_doc_ghi_nguyen_byte_va_tom_tat(tmp_path):
    """File `.json.gz` giải nén ra đúng từng byte gateway trả; manifest có sha256, byte, has_pdf, html_chars."""
    paths = VbplPaths.for_root(tmp_path)
    body = _doc_json("23658", "<p>Điều 1</p>", has_pdf=True)
    rec = crawl_doc(make_client(lambda u: (200, body)), paths, "23658")
    assert rec["status"] == "ok" and rec["id_kind"] == "numeric" and rec["has_pdf"] is True
    assert gzip.decompress(paths.doc_file("23658").read_bytes()) == body
    assert rec["bytes"] == len(body) and rec["gz_bytes"] == paths.doc_file("23658").stat().st_size
    assert rec["html_chars"] == len("<p>Điều 1</p>") and rec["year"] == "2020"
    assert paths.doc_file("23658").parent.name == shard("23658")


def test_crawl_doc_gone_5xx_va_bad_json(tmp_path):
    """400 `invalid.document.entity.not...` = gone; 500 dai dẳng = persistent_error; thân không phải JSON = bad_json."""
    paths = VbplPaths.for_root(tmp_path)
    assert crawl_doc(make_client(lambda u: (400, NOT_FOUND)), paths, "9")["status"] == "gone"
    assert crawl_doc(make_client(lambda u: (500, b"")), paths, "9")["status"] == "persistent_error"
    assert crawl_doc(make_client(lambda u: (200, b"<html>")), paths, "9")["status"] == "bad_json"
    empty = json.dumps({"success": True, "data": None}).encode()
    assert crawl_doc(make_client(lambda u: (200, empty)), paths, "9")["status"] == "empty_data"
    assert not paths.doc_file("9").exists()  # chỉ `ok` mới ghi file


def test_manifest_bo_qua_dong_do_va_lay_dong_cuoi(tmp_path):
    """Dòng cuối bị cắt dở (kill -9) bị bỏ; với cùng (kind, id) dòng sau thắng."""
    f = tmp_path / "manifest.jsonl"
    f.write_text('{"kind":"doc","id":"1","status":"net_error"}\n{"kind":"doc","id":"1","status":"ok"}\n{"kind":"doc","id"',
                 encoding="utf-8")
    assert load_latest(f)[("doc", "1")]["status"] == "ok" and len(load_latest(f)) == 1
    m = Manifest(f)
    m.append({"kind": "doc", "id": "2", "status": "gone"})
    m.close()
    assert load_latest(f)[("doc", "2")]["status"] == "gone"


def test_is_pending_resume_theo_trang_thai_va_file(tmp_path):
    """ok + file đủ byte = xong; file mất / sai kích thước = làm lại; lỗi tạm làm lại; persistent_error chỉ khi --retry-errors."""
    paths = VbplPaths.for_root(tmp_path)
    rec = crawl_doc(make_client(lambda u: (200, _doc_json("1"))), paths, "1")
    latest = {("doc", "1"): rec, ("doc", "2"): {"status": "net_error"}, ("doc", "3"): {"status": "gone"},
              ("doc", "4"): {"status": "persistent_error"}}
    assert not is_pending(latest, paths, "doc", "1")
    assert is_pending(latest, paths, "doc", "2") and is_pending(latest, paths, "doc", "9")
    assert not is_pending(latest, paths, "doc", "3") and not is_pending(latest, paths, "doc", "4")
    assert is_pending(latest, paths, "doc", "4", retry_errors=True)
    assert not is_pending(latest, paths, "doc", "3", retry_errors=True)
    paths.doc_file("1").write_bytes(b"hong")
    assert is_pending(latest, paths, "doc", "1")
    paths.doc_file("1").unlink()
    assert is_pending(latest, paths, "doc", "1")


def test_crawl_pdf_va_ssr(tmp_path):
    """PDF phải bắt đầu bằng %PDF-, 400 = file thiếu; SSR 404 / có initialDoc / không có initialDoc."""
    paths = VbplPaths.for_root(tmp_path)
    ok = crawl_pdf(make_client(lambda u: (200, b"%PDF-1.4 abc")), paths, "5", "Văn Bản Gốc.pdf")
    assert ok["status"] == "ok" and paths.pdf_file("5", "Văn Bản Gốc.pdf").read_bytes().startswith(b"%PDF-")
    assert crawl_pdf(make_client(lambda u: (200, b"<html>")), paths, "5", "a.pdf")["status"] == "not_pdf"
    assert crawl_pdf(make_client(lambda u: (400, b"{}")), paths, "5", "a.pdf")["status"] == "file_missing"
    page = _flight("<p>Chữ</p>", '{"id":"5","documentContent":{"content":"$b"},"lang":"vi"}').encode()
    assert crawl_ssr(make_client(lambda u: (200, page)), paths, "5", "slug")["status"] == "ok"
    assert paths.ssr_file("5").exists()
    assert crawl_ssr(make_client(lambda u: (404, b"")), paths, "6", "slug")["status"] == "ssr_404"
    assert crawl_ssr(make_client(lambda u: (200, b"<html></html>")), paths, "6", "")["status"] == "no_initial_doc"
    assert check_ssr(make_client(lambda u: (200, page)), "5", "slug", "<p>Chữ</p>")["status"] == "match"
    assert check_ssr(make_client(lambda u: (200, page)), "5", "slug", "<p>Khác</p>")["status"] == "mismatch"


def test_safe_filename_chan_duong_dan():
    """Tên PDF không thoát khỏi thư mục của văn bản."""
    assert safe_filename("../../etc/passwd") == "passwd"
    assert "/" not in safe_filename("a/b\\c.pdf")


# --- hợp đồng -------------------------------------------------------------------------------------------------------

def test_hop_dong_gateway():
    """Thiếu trường thì `verify_contract` ném ContractError và nêu tên trường."""
    assert check_contract(json.loads(_doc_json("1"))["data"]) == []
    bad = json.loads(_doc_json("1"))
    del bad["data"]["hasOriginalPdf"]
    bad["data"]["documentContent"] = {}
    assert set(check_contract(bad["data"])) == {"hasOriginalPdf", "documentContent.content"}
    with pytest.raises(ContractError, match="hasOriginalPdf"):
        verify_contract(make_client(lambda u: (200, json.dumps(bad).encode())), "1")
    with pytest.raises(ContractError):
        verify_contract(make_client(lambda u: (200, b"<html>")), "1")
    verify_contract(make_client(lambda u: (200, _doc_json("1"))), "1")


# --- run_pool -------------------------------------------------------------------------------------------------------

def test_run_pool_waf_dung_ca_luot(tmp_path):
    """WafBlocked ở một việc: dừng nạp việc mới, các việc đã xong vẫn được ghi, rồi ném lại."""
    m = Manifest(tmp_path / "m.jsonl")
    seen = []

    def fn(i):
        if i == 3:
            raise cl.WafBlocked("chặn")
        seen.append(i)
        return {"kind": "doc", "id": str(i), "status": "ok"}

    with pytest.raises(cl.WafBlocked):
        run_pool(range(1000), fn, 1, m, "t")
    m.close()
    assert len(seen) < 100 and ("doc", "1") in load_latest(tmp_path / "m.jsonl")


def test_run_pool_dem_theo_status(tmp_path):
    """Đếm đúng theo status và ghi đủ dòng khi chạy nhiều luồng."""
    m = Manifest(tmp_path / "m.jsonl")
    counts = run_pool(range(50), lambda i: {"kind": "doc", "id": str(i), "status": "ok" if i % 5 else "gone"}, 4, m, "t")
    m.close()
    assert counts == {"ok": 40, "gone": 10} and len(load_latest(tmp_path / "m.jsonl")) == 50


# --- chạy thử toàn bộ qua cli.main ----------------------------------------------------------------------------------

class FakeSite:
    """Site giả: sitemap 36 file (ID trong file 1), gateway trả JSON theo bảng `docs`, PDF theo `pdfs`."""

    def __init__(self, docs: dict[str, tuple[int, bytes]], pdfs: dict[str, bytes] | None = None):
        """`docs`: id -> (mã, thân); `pdfs`: id -> thân PDF."""
        self.docs, self.pdfs, self.urls = docs, pdfs or {}, []

    def __call__(self, url: str) -> tuple[int, bytes]:
        """Trả lời một URL."""
        self.urls.append(url)
        if "/sitemap/" in url:
            i = int(url.rsplit("/", 1)[1].split(".")[0])
            return 200, _xml([(f"van-ban--{k}", "2026-01-01") for k in self.docs] if i == 1 else []).encode()
        if url.endswith("/download"):
            doc_id = url.split("/buckets/vbpl/")[1].split("/")[0]
            return (200, self.pdfs[doc_id]) if doc_id in self.pdfs else (400, b"{}")
        return self.docs.get(url.rsplit("/", 1)[1], (400, NOT_FOUND))


def _run_cli(monkeypatch, tmp_path, site, *argv):
    """Chạy `cli.main` với client giả, không ngủ thật."""
    monkeypatch.setattr(cli, "GatewayClient", lambda **kw: cl.GatewayClient(**{**kw, "http_get": site,
                                                                              "sleep": lambda s: None}))
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    return cli.main(["--data-root", str(tmp_path), *argv])


def test_cli_chay_het_ngat_giua_chung_va_chay_tiep(monkeypatch, tmp_path):
    """Lượt 1 `--limit-docs 2` làm 2 văn bản; lượt 2 làm tiếp phần còn lại, không tải lại; gone / PDF được ghi đúng."""
    docs = {"10": (200, _doc_json("10")), "11": (200, _doc_json("11", "", has_pdf=True)),
            "12": (400, NOT_FOUND), "13": (200, _doc_json("13"))}
    site = FakeSite(docs, {"11": b"%PDF-1.7 ..."})
    assert _run_cli(monkeypatch, tmp_path, site, "--limit-docs", "2") == 0
    paths = VbplPaths.for_root(tmp_path)
    assert {i for (k, i) in load_latest(paths.manifest) if k == "doc"} == {"10", "11"}
    n1 = len(site.urls)

    assert _run_cli(monkeypatch, tmp_path, site, "--with-pdf") == 0
    latest = load_latest(paths.manifest)
    assert {i: latest[("doc", i)]["status"] for i in ("10", "11", "12", "13")} == {
        "10": "ok", "11": "ok", "12": "gone", "13": "ok"}
    run2 = [u.rsplit("/", 1)[1] for u in site.urls[n1:] if "/qtdc/public/doc/" in u and not u.endswith("/download")]
    assert sorted(run2) == ["10", "12", "13"]  # "10" là văn bản mẫu kiểm hợp đồng; bước docs chỉ làm 12, 13 (không tải lại 10, 11)
    assert latest[("pdf", "11")]["status"] == "ok" and ("pdf", "10") not in latest
    assert paths.pdf_file("11", "VanBanGoc 1.pdf").read_bytes() == b"%PDF-1.7 ..."

    cli.print_status(paths)
    n_before = len(site.urls)
    assert _run_cli(monkeypatch, tmp_path, site) == 0  # không còn gì để làm: chỉ kiểm hợp đồng
    assert len(site.urls) - n_before == 1


def test_cli_ids_file_va_ma_thoat(monkeypatch, tmp_path):
    """`--ids-file` giữ thứ tự và chỉ làm các ID trong file; hợp đồng sai thì mã 2; 5xx dai dẳng thì mã 1."""
    docs = {"1": (200, _doc_json("1")), "2": (200, _doc_json("2")), "3": (500, b"")}
    site = FakeSite(docs)
    f = tmp_path / "order.txt"
    f.write_text("# ưu tiên\n2\n\n2\n3\n", encoding="utf-8")
    assert _run_cli(monkeypatch, tmp_path, site, "--ids-file", str(f), "--workers", "1") == 1
    latest = load_latest(VbplPaths.for_root(tmp_path).manifest)
    assert {i for (k, i) in latest if k == "doc"} == {"2", "3"}
    assert latest[("doc", "3")]["status"] == "persistent_error"

    broken = FakeSite({"1": (200, json.dumps({"success": True, "data": {"id": "1"}}).encode())})
    assert _run_cli(monkeypatch, tmp_path / "b", broken) == 2
    assert not VbplPaths.for_root(tmp_path / "b").doc_file("1").exists()


def test_cli_waf_ma_thoat_3(monkeypatch, tmp_path):
    """Hợp đồng qua được rồi toàn 403 ở bước docs thì dừng với mã 3 và không ghi file raw nào."""
    ids = [str(i) for i in range(1, 40)]
    ok = FakeSite({"1": (200, _doc_json("1"))})

    def site(url):
        """Văn bản mẫu "1" và sitemap trả bình thường; mọi văn bản khác bị WAF chặn."""
        if "/sitemap/" in url:
            i = int(url.rsplit("/", 1)[1].split(".")[0])
            return 200, _xml([(f"x--{k}", "") for k in ids] if i == 1 else []).encode()
        return ok(url) if url.endswith("/1") else (403, b"blocked")

    assert _run_cli(monkeypatch, tmp_path, site, "--workers", "1") == 3
    paths = VbplPaths.for_root(tmp_path)
    assert not any(paths.doc_file(i).exists() for i in ids[1:])


def test_cli_sitemap_bi_chan_khong_de_lai_ban_chup_do(monkeypatch, tmp_path):
    """Một file sitemap bị 403 thì báo lỗi (mã 1), không có bản chụp dở và không crash."""
    def site(url):
        """Sitemap file 2 bị chặn."""
        return (403, b"blocked") if url.endswith("/2.xml") else (200, _xml([("x--1", "")]).encode())

    assert _run_cli(monkeypatch, tmp_path, site) == 1
    assert sm.snapshot_dirs(VbplPaths.for_root(tmp_path).raw) == []

"""
Test cho so sánh và gộp `phap_luat` ↔ `vbpl` (V-20, V-23), không cần mạng: cặp (site, dataset) giả cho cả 5 quy tắc NS-31,
bảng gộp parquet đầu ra, và đọc raw site (JSON gateway lẫn trang SSR dự phòng).
"""

import gzip
import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.vbpl.compare import compare_sets, run_compare
from vi_corpus.vbpl.manifest import Manifest
from vi_corpus.vbpl.merge import SCHEMA, decide, run_merge, site_info
from vi_corpus.vbpl.reader import REAL_TEXT_MIN, html_to_text, norm_title, read_site_html
from vi_corpus.vbpl.storage import VbplPaths, write_bytes_atomic


def page(n_chars: int, head: str = "<head><title>không tính</title><style>p{}</style></head>") -> str:
    """HTML giả có đúng `n_chars` ký tự chữ (sau khi bỏ head, thẻ, gộp khoảng trắng)."""
    return f"<!DOCTYPE html><html>{head}<body><script>var x=1;</script><p>{'a' * n_chars}</p></body></html>"


def test_html_to_text_bo_head_style_script_va_gop_khoang_trang():
    """Chữ đo bỏ `<head>`, `<style>`, `<script>`, gộp xuống dòng / `&nbsp;`; HTML rỗng hoặc hỏng cho chuỗi rỗng."""
    assert html_to_text(page(5)) == "aaaaa"
    assert html_to_text("<p>Điều&nbsp;1.\n\n  Phạm   vi</p>") == "Điều 1. Phạm vi"
    assert html_to_text("") == "" and html_to_text("   ") == ""
    assert norm_title("Thông tư\nsố 1  của\tBộ") == "Thông tư số 1 của Bộ"


def test_quy_tac_1_site_co_chu_thi_dung_site():
    """Site có chữ thật: dùng site; dataset cũng có chữ cùng cỡ thì không gắn cờ."""
    d = decide("ok", page(1000), False, page(1000))
    assert d["source_used"] == "site" and d["flag"] == "" and d["site_chars"] == 1000
    assert d["content_html"] == page(1000)
    assert decide("ok", page(1000), False, None)["source_used"] == "site"


def test_quy_tac_2_site_loi_hoac_da_go_thi_dung_dataset():
    """Site gone / lỗi / chưa crawl / khung rỗng: lấy dataset nếu có chữ thật, ghi lý do vào cờ."""
    hf = page(500)
    assert decide("gone", None, None, hf) == {"source_used": "hf", "content_html": hf, "flag": "site_gone",
                                              "site_chars": 0, "hf_chars": 500}
    assert decide("persistent_error", None, None, hf)["flag"] == "site_error"
    assert decide("missing", None, None, hf)["flag"] == "site_not_crawled"
    d = decide("ok", page(10), False, hf)  # site có khung nhưng chữ < 200
    assert d["source_used"] == "hf" and d["flag"] == "site_empty"


def test_quy_tac_3_ca_hai_rong_thi_pdf_hoac_none():
    """Cả hai không có chữ thật: site có PDF gốc -> pdf_ocr; không có -> none; dataset dưới 200 ký tự không tính."""
    thin = page(REAL_TEXT_MIN - 1)
    assert decide("ok", page(0), True, thin)["source_used"] == "pdf_ocr"
    d = decide("ok", page(0), False, None)
    assert d["source_used"] == "none" and d["flag"] == "no_text" and d["content_html"] == ""
    assert decide("gone", None, None, thin)["source_used"] == "none"
    assert decide("missing", None, None, None)["flag"] == "site_not_crawled"


def test_quy_tac_4_site_ngan_hon_dataset_hon_20_phan_tram():
    """Site ngắn hơn quá 20%: giữ bản dataset (dài hơn) + cờ review; đúng 20% thì vẫn dùng site; site dài hơn 20%: cờ site_longer."""
    d = decide("ok", page(700), False, page(1000))
    assert d["source_used"] == "hf" and d["flag"] == "review_shorter_site"
    assert decide("ok", page(800), False, page(1000))["source_used"] == "site"
    assert decide("ok", page(1300), False, page(1000))["flag"] == "site_longer"
    assert decide("ok", page(700), False, page(1000), shorter_ratio=0.5)["source_used"] == "site"  # ngưỡng chỉnh được


def _write_site(paths: VbplPaths, doc_id: str, html: str, has_pdf: bool = False) -> dict:
    """Ghi JSON gateway giả cho `doc_id` và trả dòng manifest tương ứng."""
    body = json.dumps({"success": True, "data": {"id": doc_id, "documentContent": {"content": html},
                                                 "hasOriginalPdf": has_pdf}}, ensure_ascii=False).encode()
    write_bytes_atomic(paths.doc_file(doc_id), gzip.compress(body))
    return {"kind": "doc", "id": doc_id, "status": "ok", "sha256": "s" + doc_id, "has_pdf": has_pdf}


def test_read_site_html_json_roi_ssr(tmp_path):
    """Ưu tiên JSON gateway; không có thì parse trang SSR; không có cả hai thì None; file gz hỏng cũng None."""
    paths = VbplPaths.for_root(tmp_path)
    _write_site(paths, "1", "<p>json</p>")
    assert read_site_html(paths, "1") == "<p>json</p>"
    assert read_site_html(paths, "2") is None
    text = "<p>Từ SSR</p>"
    stream = f'a:{{"initialDoc":{{"documentContent":{{"content":"$b"}}}}}}\nb:T{len(text.encode()):x},{text}'
    write_bytes_atomic(paths.ssr_file("2"), gzip.compress(f'<script>self.__next_f.push([1,{json.dumps(stream)}])</script>'.encode()))
    assert read_site_html(paths, "2") == text
    write_bytes_atomic(paths.doc_file("3"), b"khong phai gzip")
    assert read_site_html(paths, "3") is None


def test_site_info_uu_tien_json_roi_ssr():
    """JSON ok > SSR ok > trạng thái lỗi của JSON > missing."""
    latest = {("doc", "a"): {"status": "ok", "has_pdf": True, "sha256": "x"},
              ("doc", "b"): {"status": "persistent_error"}, ("ssr", "b"): {"status": "ok", "sha256": "y"},
              ("doc", "c"): {"status": "gone"}}
    assert site_info(latest, "a") == ("ok", True, "x")
    assert site_info(latest, "b") == ("ok", None, "y")
    assert site_info(latest, "c") == ("gone", None, None)
    assert site_info(latest, "z") == ("missing", None, None)


def _make_hf(tmp_path, content: dict[str, str | None], meta_ids: list[str]):
    """Ghi `metadata.parquet` và `content.parquet` giả, trả đường dẫn của hai file."""
    d = tmp_path / "raw/phap_luat/data"
    d.mkdir(parents=True)
    pq.write_table(pa.table({"id": meta_ids, "title": ["t"] * len(meta_ids)}), d / "metadata.parquet")
    pq.write_table(pa.table({"id": list(content), "content_html": list(content.values())}), d / "content.parquet")
    return d / "metadata.parquet", d / "content.parquet"


def test_compare_so_tap_id_va_thu_tu_crawl(tmp_path):
    """Đếm site-only, hf-only, hf-thin đúng; thứ tự crawl: site-only, hf-thin, phần còn lại, không trùng."""
    meta, content = _make_hf(tmp_path, {"1": page(500), "2": page(5), "9": page(500), "10": None},
                             ["1", "2", "3", "9", "10"])
    sitemap_ids = ["1", "2", "3", "4", "5"]
    out = tmp_path / "cmp"
    s = run_compare(sitemap_ids, meta, content, out)
    assert (s["overlap"], s["sitemap_only"], s["hf_only"]) == (3, 2, 2)
    assert s["hf_only_with_content_row"] == 2 and s["hf_only_with_real_text"] == 1
    assert s["hf_thin"] == 2 and s["hf_thin_without_content_row"] == 1  # "2" (chữ ngắn) và "3" (không có dòng content)
    assert (out / "sitemap_only.txt").read_text().split() == ["4", "5"]
    assert (out / "hf_only.txt").read_text().split() == ["10", "9"]
    assert (out / "crawl_order.txt").read_text().split() == ["4", "5", "2", "3", "1"]
    assert json.loads((out / "summary.json").read_text())["sitemap_total"] == 5
    summary, _ = compare_sets(["a"], set(), {})
    assert summary["sitemap_only"] == 1 and summary["sitemap_only_by_kind"] == {"other": 1}


def test_run_merge_toan_bo_va_bao_cao(tmp_path):
    """Gộp 6 ID đủ các nhánh; bảng parquet đúng cột, hash, nguồn; ID chỉ có ở dataset và ID không có dòng content đều có mặt."""
    paths = VbplPaths.for_root(tmp_path)
    meta, content = _make_hf(tmp_path, {"A": page(1000), "B": page(1000), "C": page(300), "D": page(5), "H": page(400)},
                             ["A", "B", "C", "D", "H", "E"])
    m = Manifest(paths.manifest)
    m.append(_write_site(paths, "A", page(1300)))                    # site dài hơn 20% -> site_longer
    m.append(_write_site(paths, "B", page(500)))                     # site ngắn hơn -> hf, review_shorter_site
    m.append({"kind": "doc", "id": "C", "status": "gone"})           # đã gỡ -> hf, site_gone
    m.append(_write_site(paths, "D", page(0), has_pdf=True))         # cả hai rỗng + có PDF -> pdf_ocr
    m.append(_write_site(paths, "F", page(900)))                     # chỉ site (không có trong dataset)
    m.close()
    out = tmp_path / "merged.parquet"
    rep = run_merge(paths, ["A", "B", "C", "D", "E", "F"], ["A", "B", "C", "D", "H", "E"], content, out)
    assert rep["total"] == 7  # A B C D E F + H (chỉ có ở dataset)
    t = {r["id"]: r for r in pq.read_table(out).to_pylist()}
    assert pq.read_table(out).schema == SCHEMA
    assert {k: (v["source_used"], v["flag"]) for k, v in t.items()} == {
        "A": ("site", "site_longer"), "B": ("hf", "review_shorter_site"), "C": ("hf", "site_gone"),
        "D": ("pdf_ocr", "needs_pdf_ocr"), "E": ("none", "site_not_crawled"), "F": ("site", ""),
        "H": ("hf", "site_not_crawled")}
    assert t["A"]["site_sha256"] == "sA" and t["A"]["hf_sha256"] and t["A"]["content_html"] == page(1300)
    assert t["C"]["site_sha256"] is None and t["E"]["hf_sha256"] is None and t["E"]["content_html"] == ""
    assert rep["by_source_used"] == {"site": 2, "hf": 3, "pdf_ocr": 1, "none": 1}
    assert json.loads((tmp_path / "merge_report.json").read_text())["total"] == 7
    out2 = tmp_path / "m2.parquet"
    run_merge(paths, ["A", "B"], [], content, out2, limit=1)  # --limit: chỉ ID đầu
    assert pq.read_table(out2).num_rows == 1

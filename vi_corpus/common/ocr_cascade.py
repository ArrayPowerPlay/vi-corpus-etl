"""
Nối chuỗi engine OCR VLM (vi_corpus.ocr_bakeoff.cascade, O-20) vào các nguồn PDF: phần dùng chung giữa stbook, VJOL
và (sau này) giáo trình.

- run_pages: OCR nhiều trang PDF song song (tối đa `concurrency` trang gửi đồng thời), trả kết quả theo thứ tự trang; trang lỗi font
  (J-10) được vẽ lại cả trang thay vì lấy ảnh nhúng.
- CascadePageOcr: bộ OCR có đúng giao diện mà vi_corpus.common.pdf_text.extract_pdf cần (.ocr_pages): extract_pdf gom các
  trang scan của một PDF rồi gửi một lượt, thay vì OCR tuần tự từng trang (J-04).
- Trang xoay (J-24): trang scan bị xoay 180 độ (hoặc 90 / 270) làm cả chuỗi VLM bị báo rồi rơi xuống engine baseline, engine này đọc ra chữ
  ngược rác mà bộ kiểm trang không thấy (status "ok"). Khi CascadePageOcr có tập âm tiết (vocab), mỗi trang kết thúc ở engine baseline
  hoặc bị loại sẽ được xoay thử 180 / 90 / 270 độ và chạy lại chuỗi; bản xoay chỉ thắng khi tỷ lệ âm tiết hợp lệ cao hơn rõ rệt
  (ROTATE_MIN_GAIN, ROTATE_MIN_RATE). Không có vocab thì không xoay (giữ hành vi cũ cho stbook, giáo trình).
- CascadeOcrGetter: hàm `get_ocr` nạp lười. Chỉ khi gặp trang scan đầu tiên mới dựng server vLLM (nếu --serve), chờ server
  sẵn sàng và dựng chuỗi engine; tài liệu toàn trang có chữ không tốn thời gian khởi động GPU. Engine baseline được dựng thử TRƯỚC khi bật server
  (lỗi môi trường lộ ra trong vài giây, không phải sau 9 phút chờ vLLM). Lỗi dựng bị nhớ lại và ném lại
  dưới dạng EngineUnavailable (dừng cả lượt, không loại trang âm thầm, O-24).
- Vẽ trang trong tiến trình con (GB-11, 2026-12-10): vài PDF (vd giáo trình LSĐCSVN 2021 của ABBYY FineReader 14) làm MuPDF chết
  "free(): double free detected" khi vẽ cả trang, kể cả một luồng; chết trong tiến trình chính thì cả lượt OCR dừng và chạy lại vẫn chết
  ở đúng file đó. Mọi lần vẽ cả trang (get_pixmap) của PDF có trên đĩa đi qua PageRenderer (một tiến trình con, tự dựng lại khi con chết);
  trang vẽ không được thì lấy ảnh nhúng nếu trang có đúng một ảnh, không thì trang bị loại với lý do "render_crash" (không dừng lượt).
"""

import io
import logging
import multiprocessing
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeout
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from vi_corpus.common.garbled import unknown_syllable_rate
from vi_corpus.common.ocr_cache import ocr_signature
from vi_corpus.common.unicode_clean import scrub_obj
from vi_corpus.ocr_bakeoff.cascade import CascadeOcr, EngineUnavailable, Tier

logger = logging.getLogger("vi_corpus")

# Xoay trang (J-24). Các hằng số là điểm khởi đầu, chưa đo trên trang thật.
ROTATIONS = (180, 90, 270)  # góc thử, theo thứ tự thường gặp; dừng ngay khi một góc đạt ROTATE_GOOD_RATE
ROTATE_MIN_WORDS = 20  # văn bản ít từ Latinh hơn mức này thì không đủ để so, giữ bản gốc
ROTATE_GOOD_RATE = 0.85  # tỷ lệ âm tiết hợp lệ từ mức này là đọc ổn (cùng ngưỡng lọc trang baseline của stbook, O-30), dừng thử góc khác
ROTATE_MIN_GAIN = 0.20  # bản xoay phải hơn bản gốc ít nhất chừng này
ROTATE_MIN_RATE = 0.50  # và tự nó phải đạt ít nhất chừng này

# Định dạng ảnh vLLM chắc chắn đọc được; ảnh nhúng ở định dạng khác (tiff, jb2, ...) được render lại thành PNG.
SAFE_IMAGE_EXT = frozenset({"jpg", "png", "webp", "jp2"})


RENDER_DPI = 200
RENDER_TIMEOUT = 300  # giây cho một lần vẽ trong tiến trình con; quá thì coi như hỏng
RENDER_CRASH = "render_crash"  # lý do trang bị loại khi không vẽ được (MuPDF chết)

_child_doc: dict = {}  # trong tiến trình con: {đường dẫn: tài liệu} của file đang vẽ (chỉ giữ một file)


def _render_in_child(path: str, index: int, dpi: int) -> bytes:
    """Chạy trong tiến trình con: mở (hoặc dùng lại) PDF `path`, vẽ trang `index` ở `dpi`, trả PNG."""
    import pymupdf

    doc = _child_doc.get(path)
    if doc is None:
        for old in _child_doc.values():
            old.close()
        _child_doc.clear()
        doc = _child_doc[path] = pymupdf.open(path)
    return doc[index].get_pixmap(dpi=dpi).tobytes("png")


class PageRenderer:
    """Vẽ trang PDF trong một tiến trình con riêng, để lỗi bộ nhớ của MuPDF chỉ giết tiến trình con (xem docstring đầu file)."""

    def __init__(self) -> None:
        """Chưa dựng tiến trình con; dựng lười ở lần vẽ đầu tiên."""
        self._pool: ProcessPoolExecutor | None = None

    def _reset(self) -> None:
        """Bỏ tiến trình con hiện tại (đã chết hoặc treo); lần vẽ sau dựng lại."""
        if self._pool is not None:
            for proc in list(getattr(self._pool, "_processes", {}).values()):
                proc.kill()
            self._pool.shutdown(wait=False, cancel_futures=True)
        self._pool = None

    def render(self, path: str, index: int, dpi: int = RENDER_DPI) -> bytes | None:
        """
        Vẽ trang `index` của PDF `path` thành PNG trong tiến trình con.

        Returns:
            Byte PNG, hoặc None khi tiến trình con chết / treo quá RENDER_TIMEOUT / báo lỗi (đã ghi cảnh báo).
        """
        if self._pool is None:
            self._pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        try:
            return self._pool.submit(_render_in_child, path, index, dpi).result(timeout=RENDER_TIMEOUT)
        except (BrokenProcessPool, FutureTimeout) as exc:
            logger.warning("Không vẽ được trang %d của %s (tiến trình vẽ chết / treo: %s), bỏ qua trang này", index + 1, path,
                           type(exc).__name__)
            self._reset()
        except Exception as exc:  # noqa: BLE001 - lỗi Python của MuPDF: chỉ bỏ trang đó
            logger.warning("Không vẽ được trang %d của %s: %s: %s", index + 1, path, type(exc).__name__, exc)
        return None

    def close(self) -> None:
        """Tắt tiến trình con."""
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            self._pool = None


_renderer = PageRenderer()


def render_page(page, dpi: int = RENDER_DPI) -> bytes | None:
    """
    PNG của cả trang: PDF có trên đĩa thì vẽ trong tiến trình con (PageRenderer), PDF trong bộ nhớ (không có tên file) thì vẽ tại chỗ.

    Returns:
        Byte PNG, hoặc None khi không vẽ được.
    """
    path = getattr(page.parent, "name", "") or ""
    if not path or not Path(path).is_file():
        return page.get_pixmap(dpi=dpi).tobytes("png")
    return _renderer.render(path, page.number, dpi)


def _embedded_single(page) -> tuple[bytes, str] | None:
    """Ảnh nhúng của trang khi trang có đúng một ảnh ở định dạng VLM đọc được; không thì None."""
    images = page.get_images()
    if len(images) != 1:
        return None
    info = page.parent.extract_image(images[0][0])
    ext = "jpg" if info.get("ext") in ("jpeg", "jpg") else info.get("ext", "")
    return (info["image"], ext) if ext in SAFE_IMAGE_EXT else None


def page_image_for_vlm(page, render: bool = False) -> tuple[bytes, str] | None:
    """
    Ảnh của một trang PDF để gửi cho VLM: ảnh nhúng gốc (như stbook) nếu định dạng đọc được, không thì render 200 dpi PNG.

    Args:
        page:   Trang pymupdf.
        render: True thì luôn vẽ lại cả trang (200 dpi PNG), không lấy ảnh nhúng. Dùng cho trang có lớp chữ hỏng (J-10): trang chữ
                có hình minh hoạ sẽ bị lấy nhầm hình thay vì cả trang.

    Returns:
        (byte ảnh, phần mở rộng), hoặc None khi không vẽ được trang (MuPDF chết) và cũng không có ảnh nhúng duy nhất để thay.
    """
    if not render:
        single = _embedded_single(page)
        if single is not None:
            return single
    data = render_page(page)
    if data is not None:
        return data, "png"
    return _embedded_single(page)  # vẽ hỏng: trang scan một ảnh vẫn OCR được từ ảnh nhúng


def rotate_image(data: bytes, angle: int) -> tuple[bytes, str]:
    """Xoay ảnh `angle` độ (ngược chiều kim đồng hồ, mở rộng khung cho góc 90 / 270) rồi mã hoá PNG. Returns (byte ảnh, "png")."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        buf = io.BytesIO()
        img.convert("RGB").rotate(angle, expand=True).save(buf, format="PNG")
    return buf.getvalue(), "png"


def valid_rate(text: str | None, vocab: frozenset[str]) -> float | None:
    """Tỷ lệ từ Latinh là âm tiết hợp lệ (1 - tỷ lệ âm tiết lạ) của văn bản; None nếu dưới ROTATE_MIN_WORDS từ Latinh (không đủ để so)."""
    unknown, n = unknown_syllable_rate(text or "", vocab)
    return None if n < ROTATE_MIN_WORDS else 1.0 - unknown


def render_failed() -> dict:
    """Kết quả của trang không vẽ được (cùng dạng CascadeOcr.page): bị loại, lý do RENDER_CRASH, không xoay thử."""
    return {"text": "", "status": "flagged", "tier": "none", "finish_reason": None, "reasons": [RENDER_CRASH], "rejected_text": ""}


def run_pages(cascade: CascadeOcr, pages: Iterable, concurrency: int = 32, render: Iterable[bool] | None = None,
              on_result: Callable[[int, dict], None] | None = None) -> list[dict]:
    """
    OCR các trang PDF (pymupdf.Page) bằng chuỗi engine, tối đa `concurrency` trang gửi đồng thời; trả kết quả theo thứ tự trang.

    `render` (cùng thứ tự với `pages`) cho biết trang nào phải vẽ lại cả trang thay vì lấy ảnh nhúng (xem page_image_for_vlm); None = không trang nào.

    `on_result(i, kết quả)` (nếu có) được gọi ở luồng chính ngay khi trang thứ i xong, để người gọi lưu dần (vd cache OCR theo trang): dừng giữa
    một cuốn dài thì các trang đã xong không mất (GB-13).

    Chỉ giữ khoảng 2 x concurrency ảnh trong bộ nhớ (sách 900 trang không nạp hết một lúc). Một luồng ném lỗi (ServerDown,
    EngineUnavailable) thì dừng cả lô và ném lên. `pages` phải còn sống (tài liệu chưa đóng) trong suốt lúc gọi.

    Returns:
        Danh sách kết quả CascadeOcr.page ({"text", "status", "tier", ...}), cùng thứ tự với `pages`.
    """
    flags = None if render is None else list(render)
    results: dict[int, dict] = {}
    pending: dict = {}
    count = 0

    def collect(i: int, res: dict) -> None:
        """Lưu kết quả trang i và báo cho người gọi (on_result)."""
        results[i] = res
        if on_result is not None:
            on_result(i, res)

    with ThreadPoolExecutor(concurrency) as pool:
        try:
            for i, page in enumerate(pages):
                count = i + 1
                image = page_image_for_vlm(page, bool(flags and flags[i]))
                if image is None:
                    collect(i, render_failed())
                    continue
                pending[pool.submit(cascade.page, *image)] = i
                while len(pending) >= 2 * concurrency:
                    finished, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for fut in finished:
                        collect(pending.pop(fut), fut.result())
            for fut in list(pending):
                collect(pending.pop(fut), fut.result())
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return [results[i] for i in range(count)]


class CascadePageOcr:
    """Bộ OCR cho extract_pdf dựa trên chuỗi engine VLM: nhận cả lô trang của một PDF và OCR song song."""

    def __init__(self, cascade: CascadeOcr, concurrency: int = 32, vocab: frozenset[str] | None = None) -> None:
        """
        Args:
            cascade:     Chuỗi engine đã dựng (CascadeOcr).
            concurrency: Số trang gửi đồng thời cho server.
            vocab:       Tập âm tiết tham chiếu; có thì bật xoay thử trang (J-24), None thì không xoay.
        """
        self.cascade = cascade
        self.concurrency = concurrency
        self.vocab = vocab

    def _needs_rotation_check(self, r: dict) -> bool:
        """Trang bị loại, hoặc do engine tuần tự (baseline) đọc sau khi mọi engine VLM bị báo: nghi trang xoay."""
        if RENDER_CRASH in (r.get("reasons") or []):
            return False
        return r["status"] == "flagged" or any(t.name == r["tier"] and t.serial for t in self.cascade.tiers)

    def _try_rotations(self, image: tuple[bytes, str], first: dict) -> dict:
        """
        Xoay thử trang nghi ngờ (ROTATIONS) và chạy lại chuỗi engine; trả về kết quả tốt nhất.

        `image` = (bytes, đuôi) của trang, đã vẽ sẵn ở luồng chính: hàm này chạy trong ThreadPoolExecutor mà pymupdf không an toàn đa luồng
        (vẽ trang từ nhiều luồng cùng tài liệu làm tiến trình chết "free(): double free detected", GB-11 2026-12-10).

        So bằng tỷ lệ âm tiết hợp lệ (valid_rate). Giữ `first` trừ khi bản xoay hơn ít nhất ROTATE_MIN_GAIN và đạt ROTATE_MIN_RATE; không đủ từ để
        so (văn bản gốc hoặc bản xoay) thì cũng giữ `first`. Bản được chọn có thêm khoá "rotation" (góc).
        """
        base = valid_rate(first["text"] or first.get("rejected_text"), self.vocab)
        data, ext = image
        best, best_rate = first, base if base is not None else 0.0
        for angle in ROTATIONS:
            rot_data, rot_ext = rotate_image(data, angle)
            res = self.cascade.page(rot_data, rot_ext)
            rate = valid_rate(res["text"], self.vocab)
            if rate is not None and rate >= ROTATE_MIN_RATE and rate >= (base or 0.0) + ROTATE_MIN_GAIN and rate > best_rate:
                best, best_rate = {**res, "rotation": angle}, rate
                if rate >= ROTATE_GOOD_RATE:
                    break
        return best

    def ocr_pages(self, pages: Iterable, render: Iterable[bool] | None = None,
                  on_page: Callable[[int, dict], None] | None = None) -> list[dict]:
        """
        OCR các trang (pymupdf.Page) rồi đổi mỗi kết quả thành một mục trang của extract_pdf.

        `render`: cờ từng trang, True = vẽ lại cả trang thay vì lấy ảnh nhúng (trang lỗi font, J-10).
        `on_page(i, mục trang)`: gọi ở luồng chính ngay khi mục của trang thứ i đã là kết quả cuối (trang không cần xoay thử thì ngay khi engine
        đọc xong, trang phải xoay thử thì sau bước xoay), để người gọi ghi dần vào cache (GB-13: dừng giữa cuốn 1.000 trang không mất cả cuốn).

        Returns:
            Danh sách {"text", "method": "ocr_vlm", "tier", "status"} (+ "rotation" nếu phải xoay mới đọc được, + "rejected_text" nếu trang bị loại,
            + "text_md" = markdown gốc của VLM khi khác "text", T-06), theo thứ tự trang.
            Trang flagged / blank có text rỗng.
        """
        pages = list(pages)
        flags = [False] * len(pages) if render is None else list(render)
        early_out: dict[int, dict] = {}

        def early(i: int, r: dict) -> None:
            """Báo ngay trang đã là kết quả cuối (không phải qua bước xoay thử)."""
            if self.vocab is None or not self._needs_rotation_check(r):
                early_out[i] = self._entry(r)
                on_page(i, early_out[i])

        results = run_pages(self.cascade, pages, self.concurrency, flags, on_result=early if on_page is not None else None)
        if self.vocab is not None:
            todo = [i for i, r in enumerate(results) if self._needs_rotation_check(r)]
            if todo:
                images = {i: page_image_for_vlm(pages[i], flags[i]) for i in todo}  # vẽ ở luồng chính: pymupdf không an toàn đa luồng
                todo = [i for i in todo if images[i] is not None]
                with ThreadPoolExecutor(self.concurrency) as pool:
                    for i, fixed in zip(todo, pool.map(lambda i: self._try_rotations(images[i], results[i]), todo)):
                        results[i] = fixed
                logger.info("Xoay thử %d trang nghi ngờ, %d trang đọc được sau khi xoay", len(todo), sum("rotation" in results[i] for i in todo))
        out = [early_out.get(i) or self._entry(r) for i, r in enumerate(results)]
        if on_page is not None:
            for i in range(len(out)):
                if i not in early_out:  # trang đã qua bước xoay thử (hoặc không vẽ được ảnh để xoay)
                    on_page(i, out[i])
        return out

    def _entry(self, r: dict) -> dict:
        """Đổi một kết quả CascadeOcr.page thành mục trang của extract_pdf (xem ocr_pages)."""
        entry = {"text": r["text"], "method": "ocr_vlm", "tier": r["tier"], "status": r["status"]}
        if "rotation" in r:
            entry["rotation"] = r["rotation"]
        if "rejected_text" in r:
            entry["rejected_text"] = r["rejected_text"]
        if RENDER_CRASH in (r.get("reasons") or []):
            entry["reason_ocr"] = RENDER_CRASH  # MuPDF chết khi vẽ trang: trang bị bỏ, không phải do VLM đọc hỏng
        if r.get("text_md"):
            entry["text_md"] = r["text_md"]
        entry, n = scrub_obj(entry)  # đầu ra VLM có thể chứa surrogate lẻ (JSON "\\ud835" lẻ), không ghi được UTF-8
        if n:
            logger.warning("Đầu ra OCR VLM có %d ký tự surrogate lẻ, đã thay bằng U+FFFD", n)
        return entry

    def page_text(self, image) -> str:
        """OCR một ảnh PIL (giao diện giống PageOcr, dùng khi không có lô trang)."""
        return self.cascade.page_text(image)


class CascadeOcrGetter:
    """
    Hàm `get_ocr` cho vi_corpus.common.batch_extract / extract_pdf: dựng chuỗi engine ở lần gọi đầu và nhớ kết quả.

    Gọi `close()` ở cuối lần chạy để tắt server vLLM do chính nó dựng.
    """

    def __init__(self, tiers: list[Tier], concurrency: int = 32, enabled: bool = True, serve: bool = False,
                 gpu: str | None = None, vllm_bin: str | None = None, state_dir: Path | None = None,
                 server_timeout: float = 3600, vocab: frozenset[str] | None = None) -> None:
        """
        Args:
            tiers:          Chuỗi engine (vi_corpus.ocr_bakeoff.cascade.build_tiers).
            concurrency:    Số trang gửi đồng thời cho server.
            enabled:        False thì get_ocr luôn trả None (trang scan thành needs_ocr).
            serve:          Tự dựng server vLLM bằng lệnh "serve" của engine VLM đầu chuỗi.
            gpu:            CUDA_VISIBLE_DEVICES cho server.
            vllm_bin:       Đường dẫn lệnh vllm (môi trường riêng).
            state_dir:      Thư mục ghi server.log (cần khi serve).
            server_timeout: Thời gian chờ server sẵn sàng (giây).
            vocab:          Tập âm tiết; có thì CascadePageOcr xoay thử trang nghi ngờ (J-24).
        """
        if serve and state_dir is None:
            raise ValueError("serve=True cần state_dir (nơi ghi server.log)")
        self.tiers, self.concurrency, self.enabled = tiers, concurrency, enabled
        self.serve, self.gpu, self.vllm_bin, self.state_dir = serve, gpu, vllm_bin, state_dir
        self.server_timeout = server_timeout
        self.vocab = vocab
        self._ocr: CascadePageOcr | None = None
        self._error: Exception | None = None
        self._proc = None

    def signature(self) -> str:
        """Chữ ký bộ OCR cho bộ nhớ đệm OCR (vi_corpus.common.ocr_cache.ocr_signature): chuỗi engine + có xoay thử trang hay không."""
        return ocr_signature([t.name for t in self.tiers], self.vocab is not None)

    def __call__(self) -> CascadePageOcr | None:
        """
        Bộ OCR dùng chung cho cả lần chạy, hoặc None nếu tắt OCR.

        Raises:
            EngineUnavailable: dựng server / chuỗi engine không được (lần đầu và mọi lần sau; không thử lại).
        """
        if not self.enabled:
            return None
        if self._error is not None:
            raise self._error
        if self._ocr is None:
            try:
                self._ocr = self._build()
            except Exception as exc:  # noqa: BLE001 — nhớ lỗi để không dựng lại server cho từng file
                self._error = exc if isinstance(exc, EngineUnavailable) else EngineUnavailable(
                    f"Không dựng được chuỗi OCR: {type(exc).__name__}: {exc}")
                raise self._error from exc
        return self._ocr

    def _preflight(self) -> None:
        """
        Dựng trước mọi engine không phải VLM (baseline Paddle + VietOCR) để lỗi môi trường (thiếu libGL, thư viện, mô hình) lộ ra NGAY,
        trước khi bật server vLLM (khởi động mất cỡ 9 phút mỗi GPU). Engine dựng xong được giữ lại, lần gọi đầu không dựng lại.

        Raises:
            EngineUnavailable: một engine không dựng được (kèm tên engine và lỗi gốc).
        """
        for tier in self.tiers:
            if tier.cfg.get("type") == "openai":
                continue
            try:
                tier.engine()
            except Exception as exc:  # noqa: BLE001 — mọi lỗi nạp đều là lỗi hệ thống, không phải lỗi của một trang
                raise EngineUnavailable(f"Không dựng được engine {tier.name}: {type(exc).__name__}: {exc}") from exc
            logger.info("Engine %s dựng được (kiểm trước khi bật server)", tier.name)

    def _build(self) -> CascadePageOcr:
        """Kiểm các engine không phải VLM, dựng server (nếu cần), chờ sẵn sàng rồi dựng CascadeOcr."""
        from vi_corpus.ocr_bakeoff.engines import start_server, wait_ready

        self._preflight()
        vlm = next((t for t in self.tiers if t.cfg.get("type") == "openai"), None)
        if vlm is not None:
            if self.serve:
                self.state_dir.mkdir(parents=True, exist_ok=True)
                self._proc = start_server(vlm.cfg, self.state_dir, self.gpu, self.vllm_bin)
            wait_ready(vlm.cfg["base_url"], vlm.cfg.get("health", "/models"), self.server_timeout, self._proc)
        logger.info("Chuỗi OCR sẵn sàng: %s, %d trang đồng thời", " -> ".join(t.name for t in self.tiers), self.concurrency)
        return CascadePageOcr(CascadeOcr(self.tiers), self.concurrency, self.vocab)

    def close(self) -> None:
        """Tắt server vLLM do getter này dựng (không làm gì nếu chưa dựng)."""
        from vi_corpus.ocr_bakeoff.engines import stop_server

        if self._proc is not None:
            stop_server(self._proc)
            self._proc = None

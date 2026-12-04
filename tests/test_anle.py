"""Test xử lý `anle` (AL-04, AL-05, AL-08): làm sạch, che PII, ca thử vàng `tests/data/anle_golden.jsonl`; không cần mạng, không cần dữ liệu thật."""

import json
from pathlib import Path

import pytest

from vi_corpus.anle.clean import clean_anle_pages, replace_private_use
from vi_corpus.anle.pii import ACCOUNT_TAG, EMAIL_TAG, ID_TAG, PHONE_TAG, PLATE_TAG, mask_pii

GOLDEN = [json.loads(line) for line in (Path(__file__).parent / "data" / "anle_golden.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_golden_clean(case: dict) -> None:
    """Mỗi ca vàng: các chuỗi `contains` có mặt, các chuỗi `absent` không còn trong kết quả làm sạch."""
    text, _ = clean_anle_pages(case["pages"])
    for needle in case["contains"]:
        assert needle in text, f"{case['id']}: thiếu {needle!r} trong {text!r}"
    for needle in case["absent"]:
        assert needle not in text, f"{case['id']}: còn {needle!r} trong {text!r}"


def test_private_use_counted() -> None:
    """D3: đếm ký tự private-use đã đổi hoặc bỏ."""
    text, n = replace_private_use("a\uf02db\uf098c")
    assert text == "a-bc" and n == 2


def test_running_header_removed_only_when_repeated() -> None:
    """D4: dòng đầu trang lặp ở nhiều trang bị bỏ; dòng giống nó nhưng chỉ ở một trang thì giữ."""
    pages = [f"CÔNG TY ABC - BÁO CÁO\nNội dung trang {i} có chữ.\n{i}" for i in range(1, 5)]
    text, stats = clean_anle_pages(pages)
    assert "BÁO CÁO" not in text and stats["furniture_lines"] >= 8
    text, _ = clean_anle_pages(["TÒA ÁN NHÂN DÂN HUYỆN X\nNội dung."])
    assert "TÒA ÁN NHÂN DÂN HUYỆN X" in text


def test_recipients_block_in_middle_is_kept() -> None:
    """D7: "Nơi nhận" nằm giữa văn bản dài (còn hơn 45 dòng phía sau) thì không cắt."""
    pages = ["Nơi nhận:\n" + "\n".join(f"Dòng nội dung số {i} của văn bản." for i in range(60))]
    text, stats = clean_anle_pages(pages)
    assert "Dòng nội dung số 59" in text and "tail_cut" not in stats


def test_pii_masks_phone_not_money_not_business_id() -> None:
    """D5: che số điện thoại, giữ số tiền, số hiệu bản án và mã số doanh nghiệp."""
    src = ("gọi số 0912941980 và 0912 941 980; số tiền 1.012.833.333 đồng; đăng ký doanh nghiệp số 0313689980; "
           "Bản án số 305/2021/TLPT-HC ngày 28/10/2021")
    out, counts = mask_pii(src)
    assert out.count(PHONE_TAG) == 2 and counts == {"phone": 2}
    assert "1.012.833.333" in out and "0313689980" in out and "305/2021/TLPT-HC" in out


def test_pii_ids_accounts_plates_emails() -> None:
    """D5: che số giấy tờ đi sau từ khoá, tài khoản, biển số xe và email."""
    out, counts = mask_pii("CMND số 197077756; CCCD 045179004966; hộ chiếu: HI2439552; tài khoản số 0071000123456; xe 51A-123.45; a.b@gmail.com")
    assert out.count(ID_TAG) == 3 and ACCOUNT_TAG in out and PLATE_TAG in out and EMAIL_TAG in out
    assert counts == {"email": 1, "id": 3, "account": 1, "plate": 1}
    out, counts = mask_pii("CMND Trung Quốc số: 350524200003026033")  # 18 chữ số
    assert out.endswith(ID_TAG) and counts == {"id": 1}


def test_pii_money_after_bank_account_words_is_not_an_account() -> None:
    """D5 (vòng 7): số tiền đứng sau chữ "tài khoản" (nhóm ba chữ số, hoặc trước "đồng") không bị che thành số tài khoản; số tài khoản thật vẫn bị che."""
    src = ("Công ty M chuyển vào tài khoản của ông P đứng tên số tiền 1.000.000.000 đồng; chuyển vào tài khoản bà H 700000000 đồng; "
           "sử dụng tài khoản zalo là “H” 10.000.000 đồng; số tài khoản 0071000123456 tại Vietcombank")
    out, counts = mask_pii(src)
    assert "1.000.000.000 đồng" in out and "700000000 đồng" in out and "10.000.000 đồng" in out
    assert counts == {"account": 1} and out.count(ACCOUNT_TAG) == 1 and "0071000123456" not in out


def test_pii_plate_with_spaced_hyphen_and_contract_numbers() -> None:
    """D5 (vòng 7): biển số "24B1 - 738.55", "30N - 6862" bị che; số hợp đồng + năm "08LC-2021", "03AB-2020" thì giữ."""
    out, counts = mask_pii("xe mô tô biển kiểm soát 24B1 - 738.55; Taxi 51F - 425.33; BKS 30N - 6862; biển số 51A-123.45")
    assert counts == {"plate": 4} and "738.55" not in out and "6862" not in out
    out, counts = mask_pii("Mảnh trích đo số 08LC-2021; Hợp đồng số 03AB-2020 ngày 15/6/2020")
    assert counts == {} and "08LC-2021" in out and "03AB-2020" in out


def test_other_sources_fingerprints_unchanged_without_anle_in_mix() -> None:
    """Vân tay stage của nguồn khác không đổi khi `anle` có trong PROFILES nhưng không có trong --mix; có trong --mix thì vân tay đổi (và theo CLEAN_VERSION)."""
    from tests.test_pipeline import make_cfg
    from vi_corpus.pipeline.config import PROFILES
    from vi_corpus.pipeline.runner import stage_params

    assert "anle" in PROFILES
    with_anle = make_cfg(mix={"vjol": 10})
    without = make_cfg(mix={"vjol": 10}, profiles={k: v for k, v in PROFILES.items() if k != "anle"})
    for name in ("ingest", "prepare", "language", "quality", "dedup"):
        assert stage_params(name, with_anle) == stage_params(name, without), name
    assert "anle_clean" not in stage_params("ingest", with_anle)
    assert stage_params("ingest", make_cfg(mix={"anle": 10}))["anle_clean"]


def test_vjol_and_vista_extract_versions_unchanged_by_anle_hook() -> None:
    """Hook `doc_defect` của anle không đổi extract_version của VJOL / VISTA (hook mặc định None); anle có hậu tố +op riêng để checkpoint cũ bị làm lại khi đổi ngưỡng."""
    from vi_corpus.anle.layout import ANLE_LAYOUT
    from vi_corpus.vista.layout import VISTA_LAYOUT
    from vi_corpus.vjol import extract as vx

    vocab = frozenset({"a"})
    assert vx.VJOL_LAYOUT.doc_defect is None and VISTA_LAYOUT.doc_defect is None and ANLE_LAYOUT.doc_defect is not None
    assert "+op" not in vx.version_for(vocab, None, (), vx.VJOL_LAYOUT.ocr_all_producers)
    assert "+op" in vx.version_for(vocab, None, (), ANLE_LAYOUT.ocr_all_producers)


def test_pii_two_phones_joined_and_registration_number_kept() -> None:
    """D5: hai số điện thoại nối bằng "/" hoặc "-" đều bị che; số đăng ký hộ kinh doanh giống biển số thì giữ, biển số xe thật vẫn che."""
    out, counts = mask_pii("liên hệ 0912941980/0913941981 và 0914941982-0915941983")
    assert out.count(PHONE_TAG) == 4 and counts == {"phone": 4}
    out, counts = mask_pii("Giấy chứng nhận đăng ký hộ kinh doanh số 39F8-00210 do UBND cấp; xe biển số 51A-123.45")
    assert "39F8-00210" in out and out.count(PLATE_TAG) == 1

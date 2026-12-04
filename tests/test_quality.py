"""Test hồ sơ nguồn của stage quality: font_checks của SEA-Instruct (vòng 2 chạy mẫu SEA 4k)."""

def test_font_checks_off_keeps_foreign_script_in_sft():
    """Hồ sơ SEA-Instruct (font_checks=False) không loại hội thoại có chữ Thái / Sanskrit như rác font; hồ sơ web vẫn loại."""
    from vi_corpus.pipeline.config import PROFILES
    from vi_corpus.pipeline.quality import score_metrics
    m = {"words": 200, "alpha": 0.8, "replacement": 0.0, "rep_trigram": 0.0, "dup_line": 0.0, "digit": 0.0, "symbol": 0.0,
         "upper": 0.0, "mean_word_len": 4.0, "junk_script_chars": 50, "unaccented": 0.05, "lines": 3, "url": 0.0,
         "boilerplate_line": 0.0, "short_line": 0.0, "bullet": 0.0, "end_punct": 0.5}
    _, sft = score_metrics(m, "vi", PROFILES["sea_instruct_2602"])
    _, web = score_metrics(m, "vi", PROFILES["sea_pile_v2"])
    assert "math_font_junk" not in sft and "lost_diacritics" not in sft
    assert "math_font_junk" in web and "lost_diacritics" in web

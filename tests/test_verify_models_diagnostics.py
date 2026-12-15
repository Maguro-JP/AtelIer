"""絵画モデルの採点レポートは旧スコアと診断用内訳を混同しない。"""
import json

from atelier.bench import adherence_bench, verify_models


def test_diagnostics_separates_counts_and_overlapping_qc():
    rows = [
        {"asked": ["red", "ribbon"], "missing": ["ribbon"],
         "qc": ["手が読めない（検品できない絵は崩れとして数える）", "顔が崩れた"]},
        {"asked": [], "missing": [], "qc": ["検品できない（provider error）"]},
        {"asked": ["blue"], "missing": [], "qc": []},
    ]
    assert verify_models.diagnostics({"images": 3, "rate": 0.667, "rows": rows}, 4) == {
        "generation": {"expected": 5, "png_files": 4, "scored_images": 3},
        "prompt_tags": {"measured": 3, "matched": 2, "rate": 0.667},
        "hand_qc": {"unreadable_images": 2, "flagged_images": 1, "unreadable_and_flagged_images": 1},
    }


def test_zero_measurable_words_not_zero_prompt_compliance():
    assert verify_models.diagnostics({"images": 0, "rate": 0.0, "rows": []}, 0)["prompt_tags"] == {
        "measured": 0, "matched": 0, "rate": None,
    }
    row = {"asked": ["ribbon"], "missing": ["ribbon"], "qc": []}
    assert verify_models.diagnostics({"images": 1, "rate": 0.0, "rows": [row]}, 1)["prompt_tags"] == {
        "measured": 1, "matched": 0, "rate": 0.0,
    }


def test_score_keeps_legacy_fields_and_writes_diagnostics(tmp_path, monkeypatch):
    from PIL import Image

    metadata = tmp_path / "00-s7.json"
    metadata.write_text("{}")
    Image.new("RGB", (2, 2), "black").save(tmp_path / "00-s7.png")
    Image.new("RGB", (2, 2), "red").save(tmp_path / "06-s7.png")  # metadata unavailable
    row = {"asked": ["red"], "missing": [], "qc": [], "people": ""}
    monkeypatch.setattr(adherence_bench, "score",
                        lambda _: {"images": 1, "rows": [row], "rate": 1.0, "qc_images": 0, "people_wrong": 0})
    actual = verify_models.score("example/model", tmp_path)
    assert json.loads((tmp_path / "score.json").read_text()) == actual
    assert actual.pop("diagnostics")["generation"] == {"expected": 5, "png_files": 2, "scored_images": 1}
    assert actual == {
        "repo": "example/model", "score": 0, "images": 1, "expected": 5, "rate": 1.0,
        "qc_images": 0, "people_wrong": 0, "flat": 2, "error": "", "seed": 7, "rows": [row],
    }

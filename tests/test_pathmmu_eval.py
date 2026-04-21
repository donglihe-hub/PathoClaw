from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pathoclaw.pathmmu_eval import (
    collect_samples,
    extract_option_label,
    extract_prediction_label,
    render_progress_line,
)


class PathMMUEvalTest(unittest.TestCase):
    def test_extract_option_label(self) -> None:
        self.assertEqual(extract_option_label("C) Storiform pattern"), "C")

    def test_extract_prediction_label_from_json(self) -> None:
        options = ["A) Foo", "B) Bar", "C) Baz"]
        self.assertEqual(extract_prediction_label('{"choice":"B"}', options), "B")

    def test_extract_prediction_label_rejects_non_json(self) -> None:
        options = ["A) Foo", "B) Bar", "C) Baz"]
        self.assertIsNone(extract_prediction_label("Bar", options))

    def test_collect_samples_skips_missing_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            dataset_path = root / "data.json"
            images_dir = root / "images"
            images_dir.mkdir()
            (images_dir / "present.png").write_bytes(b"img")

            payload = {
                "PubMed": {
                    "test_tiny": [
                        {
                            "No": 1,
                            "img": "present.png",
                            "question": "Q1",
                            "options": ["A) Foo", "B) Bar"],
                            "answer": "A) Foo",
                        },
                        {
                            "No": 2,
                            "img": "missing.png",
                            "question": "Q2",
                            "options": ["A) Foo", "B) Bar"],
                            "answer": "B) Bar",
                        },
                    ]
                }
            }
            dataset_path.write_text(json.dumps(payload), encoding="utf-8")

            samples, missing_images = collect_samples(
                dataset_path=dataset_path,
                images_dir=images_dir,
                split="test_tiny",
                subsets=["PubMed"],
                limit=None,
            )

            self.assertEqual(len(samples), 1)
            self.assertEqual(samples[0].image_name, "present.png")
            self.assertEqual(missing_images, 1)

    def test_render_progress_line(self) -> None:
        line = render_progress_line(completed=5, total=10, correct=4, model_errors=1, width=10)
        self.assertIn("5/10", line)
        self.assertIn("correct=4", line)
        self.assertIn("errors=1", line)
        self.assertIn("[#####-----]", line)


if __name__ == "__main__":
    unittest.main()

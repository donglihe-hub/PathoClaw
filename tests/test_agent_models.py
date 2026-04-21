from __future__ import annotations

import unittest

from pathoclaw.agent.models import FinalAnswer


class FinalAnswerTest(unittest.TestCase):
    def test_from_payload_accepts_valid_answer(self) -> None:
        answer = FinalAnswer.from_payload(
            {
                "answer": "Suspicious region near the center.",
                "rationale": "A rectangle annotation marks the main suspicious tissue.",
                "evidence_annotation_ids": ["anno-1"],
                "confidence": 0.8,
            }
        )
        self.assertEqual(answer.evidence_annotation_ids, ["anno-1"])
        self.assertEqual(answer.confidence, 0.8)

    def test_from_payload_rejects_missing_evidence(self) -> None:
        with self.assertRaises(ValueError):
            FinalAnswer.from_payload(
                {
                    "answer": "Unsure",
                    "rationale": "No evidence.",
                    "evidence_annotation_ids": [],
                    "confidence": 0.2,
                }
            )


if __name__ == "__main__":
    unittest.main()

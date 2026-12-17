import unittest

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import evm_candidate_totals as calculator
from app.services import fictional_evm_totals as exporter


class TestCandidateTotals(unittest.TestCase):

    def setUp(self):

        self.election = SimpleNamespace(
            id=1,
            status="closed",
            title="FICTIONAL CLOUD VOTING DEMO"
        )

        self.candidates = [
            SimpleNamespace(
                id=i,
                name=f"Fictional Candidate {name}"
            )
            for i, name in enumerate("ABC", 1)
        ]

        self.database = MagicMock()
        self.database.session.get.return_value = self.election

        self.candidate_model = MagicMock()

        self.candidate_model.query.filter_by.return_value \
            .all.return_value = self.candidates

        self.patcher = patch.multiple(
            calculator,
            db=self.database,
            Candidate=self.candidate_model,
            decrypt_vote_choice=lambda value: value
        )

        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def prepare_ballots(self, ballots, total=None):

        ballot_result = MagicMock()
        ballot_result.scalars.return_value = ballots

        count_result = MagicMock()
        count_result.scalar_one.return_value = (
            len(ballots) if total is None else total
        )

        self.database.session.execute.side_effect = [
            ballot_result,
            count_result
        ]

    def test_active_election(self):

        self.election.status = "active"

        with self.assertRaisesRegex(
            PermissionError, "ELECTION_NOT_CLOSED"
        ):
            calculator.calculate_evm_candidate_totals(1)

    def test_insufficient_ballots(self):

        self.prepare_ballots([1, 2])

        with self.assertRaisesRegex(
            PermissionError,
            "INSUFFICIENT_BALLOTS_FOR_EXPORT"
        ):
            calculator.calculate_evm_candidate_totals(1)

    def test_valid_candidate_totals(self):

        self.prepare_ballots(
            [1]*4 + [2]*3 + [3]*3
        )

        result = calculator.calculate_evm_candidate_totals(1)

        self.assertEqual(result["total_votes"], 10)

        self.assertEqual(
            [item["total_votes"]
             for item in result["candidate_totals"]],
            [4, 3, 3]
        )

    def test_vote_count_mismatch(self):

        self.prepare_ballots(
            [1]*4 + [2]*3 + [3]*3,
            total=11
        )

        with self.assertRaisesRegex(
            RuntimeError, "VOTE_COUNT_MISMATCH"
        ):
            calculator.calculate_evm_candidate_totals(1)

    def test_invalid_candidate(self):

        self.prepare_ballots([999])

        with self.assertRaisesRegex(
            ValueError, "INVALID_BALLOT_CANDIDATE"
        ):
            calculator.calculate_evm_candidate_totals(1)


class TestAggregateExport(unittest.TestCase):

    def setUp(self):

        self.database = MagicMock()

        self.database.session.get.return_value = (
            SimpleNamespace(
                id=1,
                status="closed",
                title="FICTIONAL CLOUD VOTING DEMO"
            )
        )

        self.authorization = SimpleNamespace(
            fictional_data_confirmed=True,
            export_enabled=True
        )

        self.authorization_model = MagicMock()

        self.authorization_model.query.filter_by \
            .return_value.one_or_none.return_value = (
                self.authorization
            )

        self.patcher = patch.multiple(
            exporter,
            db=self.database,
            VoteSyncAuthorization=self.authorization_model,
            require_standalone_export_environment=MagicMock(),
            calculate_evm_candidate_totals=MagicMock()
        )

        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def prepare_totals(self, counts):

        exporter.calculate_evm_candidate_totals.return_value = {
            "election_id": 1,
            "total_votes": sum(counts),
            "candidate_totals": [
                {
                    "candidate_id": i,
                    "candidate_name": f"Fictional Candidate {name}",
                    "total_votes": count
                }
                for i, (name, count) in enumerate(
                    zip("ABC", counts), 1
                )
            ]
        }

    def test_small_candidate_group(self):

        self.prepare_totals([7, 2, 1])

        with self.assertRaisesRegex(
            PermissionError, "SMALL_RESULT_GROUP"
        ):
            exporter.build_evm_totals_document(1)

    def test_insufficient_diversity(self):

        self.prepare_totals([10, 0, 0])

        with self.assertRaisesRegex(
            PermissionError,
            "INSUFFICIENT_RESULT_DIVERSITY"
        ):
            exporter.build_evm_totals_document(1)

    def test_export_disabled(self):

        self.authorization.export_enabled = False

        with self.assertRaisesRegex(
            PermissionError, "EXPORT_DISABLED"
        ):
            exporter.build_evm_totals_document(1)

    def test_valid_aggregate_document(self):

        self.prepare_totals([4, 3, 3])

        result = exporter.build_evm_totals_document(1)

        self.assertEqual(
            result["collection"],
            "fictional_evm_candidate_totals"
        )

        self.assertEqual(
            result["document_id"],
            "ELECTION-1-FINAL"
        )

        fields = result["document"]["fields"]

        self.assertEqual(
            fields["total_votes"]["integerValue"], "10"
        )

        self.assertEqual(
            fields["candidate_totals"]["mapValue"]["fields"],
            {
                "Fictional Candidate A": {"integerValue": "4"},
                "Fictional Candidate B": {"integerValue": "3"},
                "Fictional Candidate C": {"integerValue": "3"}
            }
        )

        self.assertTrue(
            fields["fictional_only"]["booleanValue"]
        )

        self.assertNotIn("serial_number", fields)
        self.assertNotIn("voter_id", fields)


if __name__ == "__main__":
    unittest.main()

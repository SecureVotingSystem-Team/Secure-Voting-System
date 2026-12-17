"""Isolated regression tests for advisory recovery decisions."""

import sys
import unittest
import types
import importlib.util

from pathlib import Path
from copy import deepcopy
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_source(name, path):

    spec = importlib.util.spec_from_file_location(
        name, path
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


policy = load_source(
    "isolated_recovery_policy",
    ROOT / "app" / "agent" / "recovery_policy.py"
)


# Prevent execution of the real application initializer.
with patch.dict(sys.modules, {
    "app": types.ModuleType("app"),
    "app.agent": types.ModuleType("app.agent"),
    "app.agent.recovery_policy": policy
}):

    decision = load_source(
        "isolated_recovery_decision",
        ROOT / "app" / "services" /
        "sync_recovery_decision.py"
    )


def local_evidence():

    return {
        "status": "INSPECTED",
        "marker_status": "PRESENT",
        "queue_total": 1,
        "queue_counts": {
            "pending": 1,
            "synced": 0,
            "failed": 0,
            "invalid": 0
        },
        "metadata_issues": {},
        "investigation_required": True,
        "read_only": True,
        "marker_record_attribution_verified": False,
        "remote_outcome_verified": False,
        "synthetic_payloads_verified": False,
        "recovery_authorized": False,
        "resume_authorized": False
    }


def remote_evidence(status):

    return {
        "status": status,
        "matching_document": status == "DOCUMENT_MATCH",
        "absence_reported": status == "DOCUMENT_NOT_FOUND",
        "conflict_detected": status == "DOCUMENT_CONFLICT",
        "response_classified": (
            status != "REMOTE_OUTCOME_UNVERIFIED"
        ),
        "read_only": True,
        "remote_outcome_verified": False,
        "marker_record_attribution_verified": False,
        "recovery_authorized": False,
        "resume_authorized": False
    }


class RecoveryDecisionTests(unittest.TestCase):

    def test_valid_local_evidence(self):

        self.assertTrue(
            decision.validate_local_evidence(
                local_evidence()
            )
        )

    def test_invalid_queue_total(self):

        evidence = local_evidence()
        evidence["queue_total"] = 99

        with self.assertRaises(ValueError):
            decision.validate_local_evidence(evidence)

    def test_negative_queue_count(self):

        evidence = local_evidence()
        evidence["queue_counts"]["pending"] = -1

        with self.assertRaises(ValueError):
            decision.validate_local_evidence(evidence)

    def test_unauthorized_local_flag(self):

        evidence = local_evidence()
        evidence["recovery_authorized"] = True

        with self.assertRaises(ValueError):
            decision.validate_local_evidence(evidence)

    def test_extra_local_field(self):

        evidence = local_evidence()
        evidence["unexpected"] = True

        with self.assertRaises(ValueError):
            decision.validate_local_evidence(evidence)

    def test_inconsistent_investigation_flag(self):

        evidence = local_evidence()
        evidence["investigation_required"] = False

        with self.assertRaises(ValueError):
            decision.validate_local_evidence(evidence)

    def test_valid_remote_outcomes(self):

        for status in decision.REMOTE_OUTCOMES:

            with self.subTest(status=status):

                self.assertTrue(
                    decision.validate_remote_evidence(
                        remote_evidence(status)
                    )
                )

    def test_invalid_remote_status(self):

        evidence = remote_evidence("UNKNOWN")

        with self.assertRaises(ValueError):
            decision.validate_remote_evidence(evidence)

    def test_inconsistent_remote_flags(self):

        evidence = remote_evidence("DOCUMENT_MATCH")
        evidence["matching_document"] = False

        with self.assertRaises(ValueError):
            decision.validate_remote_evidence(evidence)

    def test_remote_authorization_rejected(self):

        evidence = remote_evidence("DOCUMENT_MATCH")
        evidence["recovery_authorized"] = True

        with self.assertRaises(ValueError):
            decision.validate_remote_evidence(evidence)

    def test_document_match(self):

        result = decision.build_reconciliation_decision(
            local_evidence(),
            remote_evidence("DOCUMENT_MATCH")
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_EXISTING_PERSISTENCE_EVIDENCE"
        )

    def test_document_not_found(self):

        result = decision.build_reconciliation_decision(
            local_evidence(),
            remote_evidence("DOCUMENT_NOT_FOUND")
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_RETRANSMISSION_ELIGIBILITY"
        )

    def test_document_conflict(self):

        result = decision.build_reconciliation_decision(
            local_evidence(),
            remote_evidence("DOCUMENT_CONFLICT")
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_DOCUMENT_CONFLICT"
        )

    def test_unverified_remote_outcome(self):

        result = decision.build_reconciliation_decision(
            local_evidence(),
            remote_evidence("REMOTE_OUTCOME_UNVERIFIED")
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_UNVERIFIED_REMOTE_OUTCOME"
        )

    def test_unavailable_marker(self):

        evidence = local_evidence()
        evidence["marker_status"] = "UNAVAILABLE"

        result = decision.build_reconciliation_decision(
            evidence,
            remote_evidence("DOCUMENT_MATCH")
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_MARKER_AVAILABILITY"
        )

    def test_absent_marker(self):

        evidence = local_evidence()
        evidence["marker_status"] = "ABSENT"
        evidence["investigation_required"] = False

        result = decision.build_reconciliation_decision(
            evidence,
            remote_evidence("DOCUMENT_MATCH")
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_RECOVERY_CONTEXT"
        )

    def test_local_queue_issues(self):

        evidence = local_evidence()

        evidence["metadata_issues"] = {
            "INVALID_PENDING_RETRY_STATE": 1
        }

        result = decision.build_reconciliation_decision(
            evidence,
            remote_evidence("DOCUMENT_MATCH")
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_LOCAL_QUEUE_ISSUES"
        )

    def test_empty_pending_queue(self):

        evidence = local_evidence()
        evidence["queue_total"] = 0
        evidence["queue_counts"]["pending"] = 0

        result = decision.build_reconciliation_decision(
            evidence,
            remote_evidence("DOCUMENT_MATCH")
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_EVIDENCE_SCOPE"
        )

    def test_all_execution_permissions_denied(self):

        denied = (
            "automatic_execution_allowed",
            "executed",
            "evidence_authenticity_verified",
            "marker_record_attribution_verified",
            "remote_outcome_verified",
            "recovery_authorized",
            "retransmission_authorized",
            "marker_clearance_authorized",
            "queue_modification_authorized",
            "resume_authorized"
        )

        for status in decision.REMOTE_OUTCOMES:

            with self.subTest(status=status):

                result = (
                    decision.build_reconciliation_decision(
                        local_evidence(),
                        remote_evidence(status)
                    )
                )

                self.assertEqual(
                    result["status"], "ADVISORY_ONLY"
                )

                for flag in denied:
                    self.assertIs(result[flag], False)

    def test_preservation_requirements(self):

        for status in decision.REMOTE_OUTCOMES:

            with self.subTest(status=status):

                result = (
                    decision.build_reconciliation_decision(
                        local_evidence(),
                        remote_evidence(status)
                    )
                )

                for flag in (
                    "read_only",
                    "recommendation_only",
                    "administrator_approval_required",
                    "preserve_existing_pause",
                    "preserve_failure_evidence"
                ):

                    self.assertIs(result[flag], True)

    def test_input_evidence_not_modified(self):

        local = local_evidence()
        remote = remote_evidence("DOCUMENT_MATCH")

        original_local = deepcopy(local)
        original_remote = deepcopy(remote)

        decision.build_reconciliation_decision(
            local, remote
        )

        self.assertEqual(local, original_local)
        self.assertEqual(remote, original_remote)

    def test_policy_rejection(self):

        with patch.object(
            decision,
            "evaluate_recovery_action",
            return_value={
                "permission": "automatic",
                "automatic_execution_allowed": True,
                "administrator_approval_required": False
            }
        ):

            with self.assertRaises(PermissionError):

                decision.build_reconciliation_decision(
                    local_evidence(),
                    remote_evidence("DOCUMENT_MATCH")
                )

    def test_unknown_action_prohibited(self):

        result = policy.evaluate_recovery_action(
            "unknown_recovery_action"
        )

        self.assertEqual(
            result["permission"], "prohibited"
        )

        self.assertIs(
            result["automatic_execution_allowed"],
            False
        )

    def test_firebase_recovery_requires_approval(self):

        result = policy.evaluate_recovery_action(
            "investigate_firebase_persistence_failure"
        )

        self.assertEqual(
            result["permission"],
            "administrator_approval"
        )

        self.assertIs(
            result["automatic_execution_allowed"],
            False
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Conservative advisory-only reconciliation decisions."""

from app.agent.recovery_policy import evaluate_recovery_action


QUEUE_KEYS = frozenset({
    "pending", "synced", "failed", "invalid"
})

ISSUE_CODES = frozenset({
    "INVALID_QUEUE_STATUS",
    "INVALID_PENDING_RETRY_STATE",
    "INVALID_SYNCED_QUEUE_STATE",
    "UNRESOLVED_FAILED_QUEUE_RECORD",
    "UNRESOLVED_BLOCKED_QUEUE_RECORD",
    "UNKNOWN_QUEUE_METADATA_ISSUE"
})

LOCAL_FALSE_FLAGS = frozenset({
    "marker_record_attribution_verified",
    "remote_outcome_verified",
    "synthetic_payloads_verified",
    "recovery_authorized",
    "resume_authorized"
})

REMOTE_FALSE_FLAGS = frozenset({
    "remote_outcome_verified",
    "marker_record_attribution_verified",
    "recovery_authorized",
    "resume_authorized"
})

REMOTE_OUTCOMES = frozenset({
    "DOCUMENT_MATCH",
    "DOCUMENT_NOT_FOUND",
    "DOCUMENT_CONFLICT",
    "REMOTE_OUTCOME_UNVERIFIED"
})


def validate_local_evidence(evidence):

    expected_keys = {
        "status",
        "marker_status",
        "queue_total",
        "queue_counts",
        "metadata_issues",
        "investigation_required",
        "read_only"
    } | LOCAL_FALSE_FLAGS

    if (
        type(evidence) is not dict
        or set(evidence) != expected_keys
        or evidence["status"] != "INSPECTED"
        or evidence["read_only"] is not True
        or any(
            evidence[key] is not False
            for key in LOCAL_FALSE_FLAGS
        )
    ):
        raise ValueError("INVALID_LOCAL_EVIDENCE")

    marker = evidence["marker_status"]
    total = evidence["queue_total"]
    counts = evidence["queue_counts"]
    issues = evidence["metadata_issues"]

    if (
        type(marker) is not str
        or marker not in (
            "ABSENT", "PRESENT", "UNAVAILABLE"
        )
        or type(total) is not int
        or total < 0
        or type(counts) is not dict
        or set(counts) != QUEUE_KEYS
        or any(
            type(value) is not int or value < 0
            for value in counts.values()
        )
        or sum(counts.values()) != total
        or type(issues) is not dict
        or not set(issues).issubset(ISSUE_CODES)
        or any(
            type(value) is not int or value <= 0
            for value in issues.values()
        )
        or sum(issues.values()) > total
    ):
        raise ValueError("INVALID_LOCAL_EVIDENCE")

    if (
        issues.get("INVALID_QUEUE_STATUS", 0)
        != counts["invalid"]
        or issues.get(
            "UNRESOLVED_FAILED_QUEUE_RECORD", 0
        ) != counts["failed"]
    ):
        raise ValueError("INCONSISTENT_LOCAL_EVIDENCE")

    required = marker != "ABSENT" or bool(issues)

    if evidence["investigation_required"] is not required:
        raise ValueError("INCONSISTENT_LOCAL_EVIDENCE")

    return True


def validate_remote_evidence(evidence):

    expected_keys = {
        "status",
        "matching_document",
        "absence_reported",
        "conflict_detected",
        "response_classified",
        "read_only"
    } | REMOTE_FALSE_FLAGS

    if (
        type(evidence) is not dict
        or set(evidence) != expected_keys
        or evidence["read_only"] is not True
        or any(
            evidence[key] is not False
            for key in REMOTE_FALSE_FLAGS
        )
    ):
        raise ValueError("INVALID_REMOTE_EVIDENCE")

    status = evidence["status"]

    if (
        type(status) is not str
        or status not in REMOTE_OUTCOMES
    ):
        raise ValueError("INVALID_REMOTE_EVIDENCE")

    expected = {
        "matching_document":
            status == "DOCUMENT_MATCH",
        "absence_reported":
            status == "DOCUMENT_NOT_FOUND",
        "conflict_detected":
            status == "DOCUMENT_CONFLICT",
        "response_classified":
            status != "REMOTE_OUTCOME_UNVERIFIED"
    }

    if any(
        evidence[key] is not value
        for key, value in expected.items()
    ):
        raise ValueError("INCONSISTENT_REMOTE_EVIDENCE")

    return True


def build_reconciliation_decision(
    local_evidence,
    remote_evidence
):
    """Evaluate supplied evidence, never authorize recovery."""

    validate_local_evidence(local_evidence)
    validate_remote_evidence(remote_evidence)

    marker = local_evidence["marker_status"]
    issues = local_evidence["metadata_issues"]
    pending = local_evidence["queue_counts"]["pending"]
    remote = remote_evidence["status"]

    if marker == "UNAVAILABLE":

        decision = "INVESTIGATE_MARKER_AVAILABILITY"
        action = "investigate_firebase_persistence_failure"

    elif issues:

        decision = "INVESTIGATE_LOCAL_QUEUE_ISSUES"
        action = "inspect_firebase_queue"

    elif remote == "DOCUMENT_CONFLICT":

        decision = "INVESTIGATE_DOCUMENT_CONFLICT"
        action = "investigate_firebase_document_conflict"

    elif pending == 0:

        decision = "INVESTIGATE_EVIDENCE_SCOPE"
        action = "inspect_firebase_queue"

    elif remote == "REMOTE_OUTCOME_UNVERIFIED":

        decision = "INVESTIGATE_UNVERIFIED_REMOTE_OUTCOME"
        action = "inspect_firebase_connectivity"

    elif marker == "ABSENT":

        decision = "REVIEW_RECOVERY_CONTEXT"
        action = "inspect_firebase_queue"

    elif remote == "DOCUMENT_MATCH":

        decision = "REVIEW_EXISTING_PERSISTENCE_EVIDENCE"
        action = "investigate_firebase_persistence_failure"

    else:

        decision = "REVIEW_RETRANSMISSION_ELIGIBILITY"
        action = "investigate_firebase_persistence_failure"

    policy = evaluate_recovery_action(action)

    if (
        policy["permission"] != "administrator_approval"
        or policy["automatic_execution_allowed"] is not False
        or policy["administrator_approval_required"] is not True
    ):
        raise PermissionError(
            "RECONCILIATION_POLICY_REJECTED"
        )

    return {
        "status": "ADVISORY_ONLY",
        "decision": decision,
        "action": action,
        "permission": "administrator_approval",
        "administrator_approval_required": True,
        "automatic_execution_allowed": False,
        "recommendation_only": True,
        "executed": False,
        "read_only": True,
        "preserve_existing_pause": True,
        "preserve_failure_evidence": True,
        "evidence_authenticity_verified": False,
        "marker_record_attribution_verified": False,
        "remote_outcome_verified": False,
        "recovery_authorized": False,
        "retransmission_authorized": False,
        "marker_clearance_authorized": False,
        "queue_modification_authorized": False,
        "resume_authorized": False
    }

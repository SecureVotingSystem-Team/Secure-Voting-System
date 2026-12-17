MINIMUM_BALLOTS = 10
MINIMUM_NONZERO_CANDIDATE_VOTES = 3


def validate_main_final_totals(candidate_totals, total_votes):

    if type(total_votes) is not int:
        raise ValueError("INVALID_TOTAL_VOTES")

    if total_votes < MINIMUM_BALLOTS:
        raise PermissionError("INSUFFICIENT_BALLOTS")

    if not isinstance(candidate_totals, dict):
        raise ValueError("INVALID_CANDIDATE_TOTALS")

    if len(candidate_totals) < 2:
        raise ValueError("INSUFFICIENT_CANDIDATES")

    for name, count in candidate_totals.items():

        if not isinstance(name, str) or not name.strip():
            raise ValueError("INVALID_CANDIDATE_NAME")

        if type(count) is not int or count < 0:
            raise ValueError("INVALID_CANDIDATE_COUNT")

    if sum(candidate_totals.values()) != total_votes:
        raise ValueError("TOTAL_COUNT_MISMATCH")

    positive_counts = [
        count for count in candidate_totals.values()
        if count > 0
    ]

    if len(positive_counts) < 2:
        raise PermissionError("INSUFFICIENT_RESULT_DIVERSITY")

    if min(positive_counts) < MINIMUM_NONZERO_CANDIDATE_VOTES:
        raise PermissionError("SMALL_CANDIDATE_GROUP")

    return True


def validate_disclosed_final_totals(candidate_totals, total_votes):

    if type(total_votes) is not int or total_votes < 0:
        raise ValueError("INVALID_TOTAL_VOTES")

    if not isinstance(candidate_totals, dict):
        raise ValueError("INVALID_CANDIDATE_TOTALS")

    if len(candidate_totals) < 2:
        raise ValueError("INSUFFICIENT_CANDIDATES")

    for name, count in candidate_totals.items():

        if not isinstance(name, str) or not name.strip():
            raise ValueError("INVALID_CANDIDATE_NAME")

        if type(count) is not int or count < 0:
            raise ValueError("INVALID_CANDIDATE_COUNT")

    if sum(candidate_totals.values()) != total_votes:
        raise ValueError("TOTAL_COUNT_MISMATCH")

    return True

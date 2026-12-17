
"""Read-only candidate information responses."""

import re


def find_election_title(question, candidates):
    """Match an election title appearing in the question."""

    titles = sorted(
        {
            str(item.get("election_title"))
            for item in candidates
            if item.get("election_title")
            and item.get("election_title") != "Unavailable"
        },
        key=len,
        reverse=True,
    )

    for title in titles:
        pattern = r"(?<!\w)" + re.escape(title) + r"(?!\w)"

        if re.search(pattern, question, flags=re.IGNORECASE):
            return title

    return None


def format_candidate_information(question, data):
    """Format candidate details from approved tool data."""

    candidates = data.get("candidates", [])

    if not candidates:
        return "No candidate records are available."

    election_title = find_election_title(question, candidates)

    if election_title:
        selected = [
            item for item in candidates
            if str(item.get("election_title", "")).casefold()
            == election_title.casefold()
        ]
        heading = f"Candidates in {election_title}"
    else:
        selected = candidates
        heading = "Registered candidates"

    lines = [heading, ""]

    for index, candidate in enumerate(selected, start=1):
        lines.append(
            f"{index}. {candidate.get('name', 'Unknown')} "
            f"(Candidate ID: {candidate.get('id', 'Unavailable')})"
        )

        lines.append(
            f"   Election: {candidate.get('election_title', 'Unavailable')}"
        )

    lines.extend([
        "",
        f"Candidate records displayed: {len(selected)}",
    ])

    if len(candidates) >= data.get("limit", 100):
        lines.append(
            "Note: Candidate information is limited to the first "
            "100 registered records."
        )

    return "\n".join(lines)

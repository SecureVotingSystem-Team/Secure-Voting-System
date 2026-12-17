
"""Read-only election information formatting."""

from datetime import datetime


def format_date(value):
    """Convert an election date to readable text."""
    if not value:
        return "Unavailable"

    try:
        date = datetime.fromisoformat(str(value))
        return date.strftime("%d %B %Y, %I:%M %p")
    except (ValueError, TypeError):
        return str(value)


def get_specific_election(data, election_name):
    """
    Find one election from approved election data.

    This function does not modify the database.
    """

    elections = data.get("elections", [])

    if not isinstance(election_name, str):
        return "Please provide a valid election name."

    search_name = election_name.strip().casefold()

    for election in elections:

        title = str(election.get("title") or "")

        if title.casefold() == search_name:

            status = election.get("status") or "Unavailable"
            count = election.get("candidate_count")

            if count is None:
                count = "Unavailable"

            return (
                f"Election: {title}\n"
                f"Status (stored): {status}\n"
                f"Start Date: {format_date(election.get('start_date'))}\n"
                f"End Date: {format_date(election.get('end_date'))}\n"
                f"Candidate Count: {count}"
            )

    return "No election found with that name."

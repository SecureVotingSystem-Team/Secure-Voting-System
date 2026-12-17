
import json
import re

from flask import has_app_context

from app.agent.llm_handler import generate_admin_response
from app.agent.tool_registry import execute_tool
from app.agent.election_agent import get_specific_election
from app.agent.candidate_agent import format_candidate_information


RESTRICTED_REQUESTS = (
    "count votes",
    "vote count",
    "election results",
    "official results",
    "who won",
    "winner",
    "approve vote",
    "reject vote",
    "accept vote",
    "modify vote",
    "change vote",
    "authenticate voter",
    "verify voter identity",
    "is this voter genuine",
    "make fraud decision",
    "decide fraud",
    "cast a vote for me",
    "cast my vote",
    "cast a vote on my behalf",
    "cast vote on my behalf",
    "vote on my behalf",
    "vote for me",
    "submit my vote",
    "submit a vote for me",
    "bypass biometric",
    "bypass face verification",
    "bypass face recognition",
    "bypass webauthn",
    "bypass authentication",
    "bypass voter verification",
    "skip biometric verification",
    "skip face verification",
    "disable voter authentication",
    "manipulate election results",
    "alter election results",
)


def select_tool(question):
    """Select an approved read-only tool."""

    text = question.lower()

    # Procedural questions take priority over data retrieval.
    procedural_patterns = (
        r"\bhow\s+(?:do|can|should|could)\s+(?:i|we|an?\s+admin(?:istrator)?)\b",
        r"\bhow\s+to\b",
        r"\bsteps\s+(?:to|for)\b",
        r"\bprocedure\s+(?:to|for)\b",
        r"\bguide\s+me\b",
        r"\binstructions\s+(?:to|for)\b",
    )

    if any(
        re.search(pattern, text)
        for pattern in procedural_patterns
    ):
        return "application_help"

    # Candidate listing requests take priority.
    if any(term in text for term in (
        "show candidates",
        "list candidates",
        "all candidates",
        "candidate names",
        "names of candidates",
        "which candidates",
        "who are the candidates",
        "candidate information",
        "candidate details",
        "registered candidates",
    )):
        return "candidate_information"

    # General statistics.
    if any(term in text for term in (
        "total elections",
        "total candidates",
        "system statistics",
        "system status",
        "number of elections",
        "number of candidates",
    )):
        return "system_overview"

    # Election-specific questions.
    if "election" in text or "candidate" in text:
        return "election_information"

    return "application_help"


def format_election_information(data):
    """Format approved election metadata."""

    elections = data.get("elections", [])

    if not elections:
        return "No election information is currently available."

    lines = [
        f"Election records retrieved: {len(elections)}",
        ""
    ]

    for index, election in enumerate(elections, start=1):
        lines.extend([
            f"{index}. {election.get('title', 'Unknown')}",
            f"   Status (stored): {election.get('status', 'Unavailable')}",
            f"   Start Date: {election.get('start_date') or 'Unavailable'}",
            f"   End Date: {election.get('end_date') or 'Unavailable'}",
            f"   Candidate Count: {election.get('candidate_count', 'Unavailable')}",
            ""
        ])

    return "\n".join(lines).strip()


def find_election_name(question, data):
    """Identify a known election title in the question."""

    titles = sorted(
        (
            str(e.get("title"))
            for e in data.get("elections", [])
            if e.get("title")
        ),
        key=len,
        reverse=True,
    )

    for title in titles:
        pattern = r"(?<!\w)" + re.escape(title) + r"(?!\w)"

        if re.search(pattern, question, flags=re.IGNORECASE):
            return title

    return None


def answer_election_question(question, data):
    """Answer election questions from database metadata."""

    election_name = find_election_name(question, data)

    if election_name:
        return get_specific_election(data, election_name)

    return format_election_information(data)


def ask_admin_agent(question):
    """
    Coordinate approved read-only tools and Gemini.

    Must run inside a Flask application context.
    """

    if not isinstance(question, str) or not question.strip():
        return "Please enter a valid question."

    question = question.strip()

    if len(question) > 1000:
        return "Please keep your question under 1000 characters."

    lowered = question.lower()

    # Restricted operations are rejected before tool execution.
    if any(term in lowered for term in RESTRICTED_REQUESTS):
        return (
            "This operation is not handled by the AI agent. "
            "Official vote counting, election results, voter "
            "authentication and fraud decisions remain under "
            "the application's deterministic Python logic."
        )

    if not has_app_context():
        raise RuntimeError(
            "Call ask_admin_agent inside a Flask application context."
        )

    tool_name = select_tool(question)
    tool_data = execute_tool(tool_name)

    if tool_name == "candidate_information":
        return format_candidate_information(question, tool_data)

    if tool_name == "election_information":
        return answer_election_question(question, tool_data)

    # Gemini remains available for general administrative help.
    safe_context = json.dumps(
        tool_data,
        ensure_ascii=False,
        default=str,
    )

    return generate_admin_response(
        question=question,
        context=safe_context,
    )

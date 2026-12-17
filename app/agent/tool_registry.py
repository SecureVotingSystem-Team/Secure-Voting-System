
from app.tools.system_tools import (
    get_system_overview,
    get_election_information,
    get_application_help,
    get_candidate_information,
)


TOOL_REGISTRY = {
    "system_overview": get_system_overview,
    "election_information": get_election_information,
    "application_help": get_application_help,
    "candidate_information": get_candidate_information,
}


def execute_tool(tool_name):
    """Execute only an explicitly registered read-only tool."""

    tool = TOOL_REGISTRY.get(tool_name)

    if tool is None:
        raise ValueError("This tool is not registered.")

    return tool()

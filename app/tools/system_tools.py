from app.extensions import db
from app.models import Election, Candidate


def get_system_overview():
    """Return basic, read-only application statistics."""

    return {
        "total_elections": Election.query.count(),
        "total_candidates": Candidate.query.count(),
        "message": "Read-only system overview."
    }


def get_election_information():
    """Return non-sensitive election metadata."""

    elections = Election.query.order_by(
        Election.id.desc()
    ).limit(20).all()

    return {
        "elections": [
            {
                "title": election.title,
                "status": election.status,
                "start_date": (
                    election.start_date.isoformat()
                    if election.start_date else None
                ),
                "end_date": (
                    election.end_date.isoformat()
                    if election.end_date else None
                ),
                "candidate_count": len(election.candidates)
            }
            for election in elections
        ]
    }


def get_application_help():
    """Return verified application features and workflow guidance."""

    return {
        "application": "AI-Powered Secure Voting System",

        "features": [
            "User registration and login",
            "Face verification and liveness detection",
            "Election and candidate management",
            "Vote submission",
            "Fraud monitoring",
            "Administrative dashboard",
            "Central Agent system health monitoring",
            "Operational incident history",
            "Intelligent diagnosis and decision-making",
            "Controlled automatic health rechecks",
            "Administrator notifications"
        ],

        "administrative_workflows": {

            "create_election": {
                "required_role": "administrator",
                "steps": [
                    "Log in using an administrator account.",
                    "Open the administrative dashboard.",
                    "Locate the election creation form.",
                    "Enter the election title.",
                    "Enter a description if required.",
                    "Provide the election start date and time.",
                    "Provide the election end date and time.",
                    "Review the election status. The backend default is draft.",
                    "Review the entered information and submit the form.",
                    "Check the application confirmation and election listing."
                ],
                "required_fields": [
                    "Election title",
                    "Start date",
                    "End date"
                ],
                "note": (
                    "Election creation is performed by the administrator "
                    "through the application, not by the AI assistant."
                )
            },

            "system_health_monitoring": {
                "steps": [
                    "Log in as an administrator.",
                    "Open the administrative dashboard.",
                    "Review database and application server health.",
                    "Review CPU and memory utilization.",
                    "Check the latest monitoring status.",
                    "Review operational incident history when necessary."
                ]
            },

            "intelligent_diagnosis": {
                "steps": [
                    "Open the Central Agent intelligence panel.",
                    "Review current operational issues.",
                    "Review possible causes and recommended actions.",
                    "Check recurring incident information.",
                    "Treat suggested causes as hypotheses, not verified conclusions."
                ]
            },

            "controlled_recovery": {
                "description": (
                    "The Central Agent can repeat health checks "
                    "and retry connectivity checks."
                ),
                "automatic_process_restart": False,
                "cooldown_seconds": 60,
                "maximum_attempts_per_action": 3,
                "attempt_window_minutes": 15
            },

            "administrator_notifications": {
                "steps": [
                    "Open the coordination and notifications panel.",
                    "Review current component statuses.",
                    "Review critical and warning notifications.",
                    "Investigate recurring operational incidents.",
                    "Do not interpret operational alerts as election outcomes."
                ]
            }
        },

        "monitoring_scope": {
            "actively_monitored": [
                "Database",
                "Application server",
                "CPU",
                "Memory"
            ],
            "not_continuously_monitored": [
                "Face verification",
                "CCTV monitoring",
                "AI chatbot"
            ]
        },

        "ai_role": (
            "The AI assistant provides explanations and "
            "administrative assistance only."
        ),

        "restrictions": [
            "Cannot create or modify election records directly.",
            "Cannot submit, modify or count votes.",
            "Cannot determine official election results.",
            "Cannot authenticate or reject voters.",
            "Cannot make final fraud decisions.",
            "Cannot automatically restart application processes."
        ]
    }


def get_candidate_information():
    """Return approved, read-only candidate information."""

    candidates = Candidate.query.order_by(Candidate.id.asc()).limit(100).all()

    return {
        "candidates": [
            {
                "id": candidate.id,
                "name": candidate.name,
                "election_id": candidate.election_id,
                "election_title": (
                    candidate.election.title
                    if candidate.election else "Unavailable"
                ),
            }
            for candidate in candidates
        ],
        "records_returned": len(candidates),
        "limit": 100,
    }


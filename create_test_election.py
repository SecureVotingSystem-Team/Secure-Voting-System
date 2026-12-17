from datetime import datetime, timedelta

from app import create_app
from app.extensions import db
from app.models import Election, Candidate


app = create_app()


with app.app_context():

    election = Election(
        title="Student Council Election 2026",
        description="Demo election for the Secure Voting System.",
        start_date=datetime.utcnow() - timedelta(hours=1),
        end_date=datetime.utcnow() + timedelta(days=7),
        status="active"
    )

    db.session.add(election)

    db.session.commit()


    candidate1 = Candidate(
        name="Rahul Sharma",
        election_id=election.id
    )

    candidate2 = Candidate(
        name="Priya Patel",
        election_id=election.id
    )

    candidate3 = Candidate(
        name="Amit Kumar",
        election_id=election.id
    )


    db.session.add(candidate1)
    db.session.add(candidate2)
    db.session.add(candidate3)

    db.session.commit()


    print("Election created successfully.")
    print("Election ID:", election.id)
    print("Candidates created successfully.")
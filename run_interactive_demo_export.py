import argparse

from run_synthetic_export import create_export_app
from app.services.synthetic_export_worker import (
    run_synthetic_export_cycle
)


def main():
    parser = argparse.ArgumentParser(
        description="Fictional demonstration export worker"
    )

    parser.add_argument(
        "--fictional-only",
        action="store_true",
        required=True
    )

    parser.parse_args()

    app = create_export_app()

    result = run_synthetic_export_cycle(
        app,
        limit=1
    )

    print(result)


if __name__ == "__main__":
    main()

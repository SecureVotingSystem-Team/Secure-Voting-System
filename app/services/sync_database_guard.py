import hashlib

from types import MappingProxyType

from sqlalchemy import text

from app.extensions import db


EXPECTED_TRIGGER_SHA256 = MappingProxyType({
    "limit_demo_queue_records":
        "dc61ea9b97f631fdc8d84810b9eaedc3a7f924957f79729b1da7a54eceef4b2e",
    "protect_demo_candidate_delete":
        "5cb98c79fba37a0fe8d63a0b8cc939e4c4cb49a2863ab6090370918e6f121cba",
    "protect_demo_candidate_insert":
        "167fa1b61496d735144e7f6331b400696b8dd72db02de13ce051a8ca5f5f09d2",
    "protect_demo_candidate_update":
        "77d0a25f69aa7c05463632909fdc2d7c81b43667e31a5093d2c3d28f68aac1c0",
    "protect_demo_election_delete":
        "c3e1b42e1a49ce08bc02f3f9af1347d445d2b024989043cb2beb1aab84c3b9b6",
    "protect_demo_election_update":
        "9490a041aaecdd2437863b99ce26eed0b81fe98032777c889626ad632e18cd45",
    "protect_demo_participation_insert":
        "0e782868dfa4a24f84a612d50efed99c14ee8816bbe400ddae0637bab07925a0",
    "protect_demo_participation_update":
        "eb87e008168ec8c9935ab17741f4d58f588a7d8d55d49914719d47552509c123",
    "protect_demo_queue_delete":
        "d4f601cf5d7e3ce210502ebfdd996daff3278e43bb54927750533bcf0bd75744",
    "protect_demo_queue_identity":
        "0ac25fcb4e4dcf87f2c91cd173f93fa9e1b0f19e62d057d6dba23f8211844578",
    "protect_demo_registration_delete":
        "6506b56f291fb361f87b752d67adae41a53044f4440a576fbfbbb276dcd1135c",
    "protect_demo_registration_update":
        "d056808a832cb92a0f2bb4352b1b63fdd08b8f7e1af2bab3e09b7f40882a453a",
    "protect_demo_vote_insert":
        "8b1ba784b2d34070c3f4002c8ab94453ff6daa09e120631491ae85682516ac90",
    "protect_demo_vote_update":
        "b3cdbd8a0f830b76eb32fbfb804230aba55f725ee51ea7d3a605fed5beb926e4",
    "validate_demo_export_authorization":
        "19ace54e5b97211be9152fc969797058e2dc9da2aae6e4ebe0468085b754ac98",
    "validate_demo_queue_insert":
        "da0fae438a7ff97602cd3c06ed238cbf763300d4795b5eb8e9366282ff80af96",
    "validate_demo_registration":
        "11c77646f165e0b56530f3288921f718d8d2262ea879ebcef76250fb053d6654",
})


REQUIRED_TRIGGERS = frozenset(
    EXPECTED_TRIGGER_SHA256
)


class SyncDatabaseProtectionError(RuntimeError):

    pass


def verify_sync_database_protection():

    connection = db.session.connection()

    if connection.dialect.name != "sqlite":

        raise SyncDatabaseProtectionError(
            "SQLITE_DATABASE_REQUIRED"
        )

    foreign_keys = connection.execute(
        text("PRAGMA foreign_keys")
    ).scalar()

    if foreign_keys != 1:

        raise SyncDatabaseProtectionError(
            "FOREIGN_KEY_PROTECTION_DISABLED"
        )

    recursive_triggers = connection.execute(
        text("PRAGMA recursive_triggers")
    ).scalar()

    if recursive_triggers != 1:

        raise SyncDatabaseProtectionError(
            "RECURSIVE_TRIGGER_PROTECTION_DISABLED"
        )

    existing_triggers = dict(
        connection.execute(
            text(
                "SELECT name, sql FROM sqlite_master "
                "WHERE type = 'trigger'"
            )
        ).all()
    )

    if not REQUIRED_TRIGGERS.issubset(
        existing_triggers
    ):

        raise SyncDatabaseProtectionError(
            "REQUIRED_DATABASE_TRIGGERS_MISSING"
        )

    for name, expected_hash in (
        EXPECTED_TRIGGER_SHA256.items()
    ):

        definition = existing_triggers[name]

        if not isinstance(definition, str):

            raise SyncDatabaseProtectionError(
                "DATABASE_TRIGGER_DEFINITION_INVALID"
            )

        actual_hash = hashlib.sha256(
            definition.encode("utf-8")
        ).hexdigest()

        if actual_hash != expected_hash:

            raise SyncDatabaseProtectionError(
                "DATABASE_TRIGGER_DEFINITION_MISMATCH"
            )

    return True

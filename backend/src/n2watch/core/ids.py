"""IDs of N2Watch's own resources in addresses: random UUIDs (ADR-0002)."""

import uuid


def parse_resource_id(text: str) -> uuid.UUID | None:
    """The UUID an address holds, or None when it holds something else.

    Something that is not a UUID names nothing, so a route answers None exactly
    as it answers an ID that names nothing of the user's: not found, rather
    than a validation error that would tell the two apart.
    """
    try:
        return uuid.UUID(text)
    except ValueError:
        return None

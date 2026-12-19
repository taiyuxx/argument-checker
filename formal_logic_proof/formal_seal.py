# SPDX-License-Identifier: Zlib
"""Content digests for change detection. These are not digital signatures."""

import json
from hashlib import sha256


def digest(data):
    if type(data) is not bytes:
        data = json.dumps(
            data, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
        ).encode()
    return sha256(data).hexdigest()


def binding(obj):
    # Seal *all* non-volatile task details in the approval; the Word seal covers the rest.
    return digest(
        {
            k: obj.get(k)
            for k in (
                "id",
                "owner",
                "question",
                "plans",
                "approval",
                "evidence",
                "requests",
                "history",
                "rounds",
                "answer",
                "disposition",
                "logic_state",
            )
        }
    )

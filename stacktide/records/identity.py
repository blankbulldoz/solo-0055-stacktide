import hashlib
import json


def canonical_bytes(document):
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(document):
    return hashlib.sha256(canonical_bytes(document)).hexdigest()

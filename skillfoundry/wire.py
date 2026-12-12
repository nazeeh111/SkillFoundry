"""Reject ambiguous JSON before constructing external requests, panels or replies."""

import json
import math


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def _invalid(_):
    raise ValueError("nonfinite JSON number")


def _check(value, level=0):
    if level > 64:
        raise ValueError("excessive JSON nesting")
    if isinstance(value, dict):
        for k, v in value.items():
            k.encode("utf-8")
            _check(v, level + 1)
    elif isinstance(value, list):
        for v in value:
            _check(v, level + 1)
    elif isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("nonfinite JSON number")


def loads(data):
    try:
        result = json.loads(data, object_pairs_hook=_unique, parse_constant=_invalid)
        _check(result)
        return result
    except RecursionError as error:
        raise ValueError("excessive JSON nesting") from error

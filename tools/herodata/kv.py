"""Minimal, tolerant Valve KeyValues (KV1) reader for Dota's npc scripts.

Handles quoted and unquoted tokens, // comments, {} blocks, [$CONDITION] tags (dropped), #base / #include lines
(returned so the caller can resolve them) and duplicate keys (blocks merge, scalars: last one wins, like the game).
Returns plain dicts (insertion-ordered).
"""
import re

_TOK = re.compile(r'\s*(?:(//[^\n]*)|("(?:[^"\\]|\\.)*")|(\{)|(\})|(\[[^\]\n]*\])|(#\w+[^\n]*)|([^\s{}"\[\]]+))', re.S)


def tokens(text):
    pos, n = 0, len(text)
    while pos < n:
        m = _TOK.match(text, pos)
        if not m:
            if text[pos:].strip() == "":
                return
            raise ValueError("KV parse error near %r" % text[pos:pos + 40])
        pos = m.end()
        com, q, lb, rb, cond, directive, bare = m.groups()
        if com is not None or cond is not None:
            continue
        if directive is not None:
            yield ("dir", directive.strip())
        elif q is not None:
            yield ("str", q[1:-1])
        elif lb:
            yield ("{", None)
        elif rb:
            yield ("}", None)
        elif bare is not None:
            yield ("str", bare)


def _merge(d, k, v):
    if k in d and isinstance(d[k], dict) and isinstance(v, dict):
        for kk, vv in v.items():
            _merge(d[k], kk, vv)
    else:
        d[k] = v


def parse(text):
    """-> (dict, [directives])"""
    if text.startswith("﻿"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    root, stack, dirs = {}, [], []
    cur = root
    key = None
    for kind, val in tokens(text):
        if kind == "dir":
            dirs.append(val)
        elif kind == "str":
            if key is None:
                key = val
            else:
                _merge(cur, key, val)
                key = None
        elif kind == "{":
            if key is None:
                key = ""          # anonymous block: tolerate
            new = {}
            stack.append((cur, key))
            cur = new
            key = None
        else:  # }
            if not stack:
                continue          # stray brace: tolerate
            parent, k = stack.pop()
            _merge(parent, k, cur)
            cur = parent
            key = None
    while stack:                    # unclosed blocks at EOF: close them
        parent, k = stack.pop()
        _merge(parent, k, cur)
        cur = parent
    return root, dirs


def load(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse(f.read())

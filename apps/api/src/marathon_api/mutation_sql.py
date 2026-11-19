"""A deliberately small SQL statement envelope for trusted mutation code.

Only one SELECT, INSERT or UPDATE is permitted. This is not a general SQL parser
or an SQL-injection boundary: PostgreSQL still validates the statement grammar.
The scanner establishes statement boundaries without interpreting comment/string
contents. Unsupported lexical forms fail closed rather than guessing their meaning.
"""

from collections.abc import Iterator

_SPACE = " \t\n\r\f\v"
_LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
_IDENTIFIER = _LETTERS + "0123456789$"


def _quoted_end(sql: str, start: int, quote: str, *, escapes: bool = False) -> int:
    pos = start + 1
    while pos < len(sql):
        char = sql[pos]
        if char == "\\":
            # Ordinary strings depend on standard_conforming_strings. Reject
            # ambiguous backslashes; explicit E strings have defined escapes.
            if quote == "'" and not escapes:
                raise ValueError
            if escapes:
                pos += 2
                continue
        if char == quote:
            if pos + 1 < len(sql) and sql[pos + 1] == quote:
                pos += 2
                continue
            return pos + 1
        pos += 1
    raise ValueError


def _tokens(sql: str) -> Iterator[str]:
    pos = 0
    while pos < len(sql):
        char = sql[pos]
        if char in _SPACE:
            pos += 1
        elif sql.startswith("--", pos):
            pos += 2
            while pos < len(sql) and sql[pos] not in "\r\n":
                pos += 1
        elif sql.startswith("/*", pos):
            depth = 1
            pos += 2
            while depth and pos < len(sql):
                if sql.startswith("/*", pos):
                    depth += 1
                    pos += 2
                elif sql.startswith("*/", pos):
                    depth -= 1
                    pos += 2
                else:
                    pos += 1
            if depth:
                raise ValueError
        elif char in "'\"":
            pos = _quoted_end(sql, pos, char)
            yield "value"
        elif char in _LETTERS:
            start = pos
            while pos < len(sql) and sql[pos] in _IDENTIFIER:
                pos += 1
            word = sql[start:pos].upper()
            if word == "U" and sql.startswith("&", pos):
                raise ValueError  # Unicode escape syntax is outside this envelope.
            if word == "E" and sql.startswith("'", pos):
                pos = _quoted_end(sql, pos, "'", escapes=True)
                yield "value"
            else:
                yield word
        elif char == "$":
            # Require an unambiguous token boundary and an ASCII PostgreSQL tag.
            if pos and sql[pos - 1] not in _SPACE + "(,=":
                raise ValueError
            end = pos + 1
            if end < len(sql) and sql[end] in _LETTERS:
                end += 1
                while end < len(sql) and sql[end] in _IDENTIFIER.replace("$", ""):
                    end += 1
            if end >= len(sql) or sql[end] != "$":
                raise ValueError
            delimiter = sql[pos : end + 1]
            close = sql.find(delimiter, end + 1)
            if close < 0:
                raise ValueError
            pos = close + len(delimiter)
            yield "value"
        elif char in "();":
            pos += 1
            yield char
        elif char.isascii() and (char.isdigit() or char in ",.[]:+-*/%<>=~!@#^&|?:"):
            pos += 1
            yield "value"
        else:
            raise ValueError


def permitted_mutation_statement(statement: str) -> bool:
    """Fail closed unless a single supported statement envelope is established.

    One trailing semicolon and comments are allowed. All transaction operations,
    CTEs, DDL, DO/CALL/COPY, empty input and unsupported/malformed lexical forms
    are rejected. Quoted values/identifiers never become executable separators.
    """
    if "\x00" in statement or any(0xD800 <= ord(char) <= 0xDFFF for char in statement):
        return False
    depth, count, ended = 0, 0, False
    try:
        for token in _tokens(statement):
            if ended:
                return False
            if count == 0 and token not in {"SELECT", "INSERT", "UPDATE"}:
                return False
            count += 1
            if token == "(":
                depth += 1
            elif token == ")":
                depth -= 1
                if depth < 0:
                    return False
            elif token == ";":
                if depth:
                    return False
                ended = True
        return count > 1 + int(ended) and depth == 0
    except ValueError:
        return False

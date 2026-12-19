"""Text search by words (S-160).

A whole question used to be matched as one substring, so a question of three words found nothing.
Here a row matches when its name holds a word of the question, or its text holds at least half of
the words; the row that holds more of the question comes first.
"""
import re

from sqlalchemy import case, or_

MIN_WORD_CHARS = 3  # a shorter word is searched only when the question has no longer one
MAX_WORDS = 8


def search_words(query: str) -> list[str]:
    """The words a search looks for: lower case, each once, in the order of the question."""
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", query.lower())))
    longer = [word for word in words if len(word) >= MIN_WORD_CHARS]
    return (longer or words or [query.strip().lower()])[:MAX_WORDS]


def _words_found(column, words: list[str]):
    found = [case((column.ilike(f"%{word}%"), 1), else_=0) for word in words]
    return sum(found[1:], found[0])


def word_match(name, text, words: list[str]):
    """(filter, score) of a search by words over a name column and a text column.

    The score counts 2 for each word found in the name and 1 for each found in the text; it is
    labelled "score" so a statement can select it and order by it.
    """
    in_name, in_text = _words_found(name, words), _words_found(text, words)
    return or_(in_name >= 1, in_text >= (len(words) + 1) // 2), (2 * in_name + in_text).label("score")

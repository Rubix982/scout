"""Looking for a term's stem first only saves time: it never hides a match."""

import pytest

from src.funding.view import _topic_points
from src.watch.topics import folded, load_topics, stem

TOPICS = load_topics()
TERMS = [(term, pattern) for topic in TOPICS for term, pattern in topic.terms]


def test_every_term_is_found_however_it_is_written():
    for term, pattern in TERMS:
        word = term.removesuffix("*")
        for text in (word, word.upper(), word.title(), f"the {word}s, and", word.replace("s", "\u017f").replace("k", "\u212a"),
                     word.replace("i", "\u0130"), word.replace("i", "\u0131")):
            if pattern.search(text):
                assert stem(term) in folded(text), (term, text)


@pytest.mark.parametrize("term, pattern", TERMS[:5])
def test_points_are_three_in_the_name_and_one_in_the_text(term, pattern):
    word = term.removesuffix("*")
    points = lambda name, text: sum(p for p, found in _topic_points(name, text, TOPICS).values() if term in found)
    assert points(word, "") >= 3 > points("Acme", word) >= 1

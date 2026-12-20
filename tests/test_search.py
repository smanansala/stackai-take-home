import math

import numpy as np

import pytest
from app.bm25 import BM25
from app.tokenizer import stem, tokenize


# ---------------------------------------------------------------- tokenizer (D33)
def test_codes_are_kept_whole_and_their_parts_are_added():
    assert tokenize("HPS-C143") == ["hps-c143", "hps", "c143"]
    assert tokenize("Rule 1926.451(d)(10)") == ["rul", "1926.451", "1926", "451", "d", "10"]


def test_amounts_lose_the_dollar_sign_and_the_thousands_comma():
    assert tokenize("The deductible is $2,500.") == ["the", "deductibl", "is", "2500"]
    assert tokenize("1,500 lb-f/in2") == ["1500", "lb-f/in2", "lb", "f", "in2"]


def test_a_list_comma_is_not_a_thousands_comma():
    assert tokenize("items 1,2,3") == ["item", "1,2,3", "1", "2", "3"]
    assert tokenize("a,b") == ["a,b", "a", "b"]


def test_dates_and_percentages():
    assert "01/2023" in tokenize("Edition 01/2023") and "2023" in tokenize("Edition 01/2023")
    assert tokenize("45 percent, or 45%") == ["45", "percent", "or", "45"]


def test_soft_hyphens_and_curly_apostrophes_do_not_split_words():
    assert tokenize("syn\u00adthetic") == ["synthetic"]
    assert tokenize("owner\u2019s") == ["owner", "s"]


# ---------------------------------------------------------------- BM25 (D34)
DOCS = [["apple", "banana", "apple"], ["banana", "cherry"], ["cherry", "cherry", "date", "egg"]]


def test_scores_match_a_hand_calculation():
    index = BM25.build(DOCS, k1=1.5, b=0.75)
    n, df = 3, 2  # "banana" appears in two chunks
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    avg = (3 + 2 + 4) / 3

    def part(tf, dl):
        return idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * dl / avg))

    s = index.scores(["banana"])
    assert np.allclose(s, [part(1, 3), part(1, 2), 0.0])


def test_a_rarer_term_scores_higher_and_unknown_terms_score_zero():
    index = BM25.build(DOCS)
    assert index.scores(["apple"])[0] > index.scores(["banana"])[0]
    assert not index.scores(["zebra"]).any()


def test_top_orders_by_score_then_chunk_number_and_drops_zeros():
    index = BM25.build([["a", "b"], ["a", "b"], ["c"]])
    assert [i for i, _ in index.top(["a"], 5)] == [0, 1]
    assert index.top(["a"], 1)[0][0] == 0
    assert index.top(["zebra"], 5) == []


def test_a_repeated_query_term_counts_once():
    index = BM25.build(DOCS)
    assert np.allclose(index.scores(["apple", "apple"]), index.scores(["apple"]))


def test_an_empty_index_returns_nothing():
    index = BM25.build([])
    assert index.top(["a"], 3) == [] and index.size == 0


def test_save_and_load_give_the_same_scores(tmp_path):
    index = BM25.build(DOCS, k1=1.2, b=0.6)
    index.save(tmp_path)
    loaded = BM25.load(tmp_path)
    assert loaded.check() and (loaded.k1, loaded.b) == (1.2, 0.6)
    assert np.allclose(loaded.scores(["banana", "cherry"]), index.scores(["banana", "cherry"]))


@pytest.mark.parametrize("forms", [
    "deductible deductibles", "cancel cancelled cancelling cancels", "damage damaged damaging damages",
    "policy policies", "bill billing bills", "cover covered covering covers",
])
def test_forms_of_a_word_give_one_term(forms):
    assert len({stem(word) for word in forms.split()}) == 1


def test_codes_amounts_and_short_words_are_not_stemmed():
    assert tokenize("HPS-C143 clause 4.2.1 $2,500 gas 1990s") == ["hps-c143", "hps", "c143", "claus", "4.2.1", "4", "2", "1",
                                                                  "2500", "gas", "1990s"]

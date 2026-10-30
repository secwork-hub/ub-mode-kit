from calc import classify, sum_evens, sum_odds


def test_classify_basic():
    assert classify(-1) == "neg"
    assert classify(0) == "zero"
    assert classify(4) == "small even"


def test_sums():
    assert sum_evens([1, 2, 3, 4]) == 6
    assert sum_odds([1, 2, 3, 4]) == 4

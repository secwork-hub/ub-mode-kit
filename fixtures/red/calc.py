"""Fixture for checking crapper / dryer / mutator behaviour."""


def classify(n):
    if n < 0:
        return "neg"
    elif n == 0:
        return "zero"
    elif n < 10:
        if n % 2 == 0:
            return "small even"
        return "small odd"
    elif n < 100:
        if n % 3 == 0 and n % 5 == 0:
            return "fizzbuzz"
        if n % 3 == 0:
            return "fizz"
        if n % 5 == 0:
            return "buzz"
        return "medium"
    return "big"


def sum_evens(items):
    total = 0
    for item in items:
        if item % 2 == 0:
            total = total + item
    return total


def sum_odds(items):
    total = 0
    for item in items:
        if item % 2 == 1:
            total = total + item
    return total


def unused_branch(flag):
    if flag:
        return 1
    return 2

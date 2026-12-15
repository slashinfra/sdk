from app import add, slugify, word_count


def test_add():
    assert add(2, 3) == 5


def test_slugify():
    assert slugify("Hello, World!") == "hello-world"


def test_word_count():
    assert word_count("one two two") == {"one": 1, "two": 2}

from decimal import localcontext

import pytest

from paco.review_spans import aligned, marked


def test_literal_spans():
    text = "¿$ 85,937.16 or $1.5 billion? $0.03 per day. $0.03 per day."
    with localcontext() as c:
        c.prec = 3
        result = marked(text)
    assert [x["value"] for x in result] == ["85937.16", "1500000000", "0.03", "0.03"]
    assert all(text[x["start"] : x["end"]] == x["surface"] and x["marker"] == "$" for x in result)
    assert len({x["start"] for x in result}) == 4


def test_no_fabricated_currency():
    assert marked("python 3.6, USD 70, $67, 889.36, $12,34 and -$1, $2k") == []
    assert marked("$1234567890123456789") == []
    assert "unit" not in marked("Why $50?")[0]


def test_rows():
    t = "A\t B\t\tC\r\n1\t  2\t 3\ntruncated\trow"
    assert [[t[a:b] for a, b in row] for row in aligned(t, 3)] == [["A", "B", "C"], ["1", "2", "3"]]
    with pytest.raises(ValueError):
        aligned(t, 1)


@pytest.mark.parametrize("bad", ["", "a" * 1601])
def test_limits(bad):
    with pytest.raises(ValueError):
        marked(bad)
    with pytest.raises(ValueError):
        aligned(bad, 3)

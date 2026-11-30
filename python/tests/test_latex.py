# mypy: disable-error-code="empty-body"
from __future__ import annotations

from egglog import (
    EGraph,
    Expr,
    Latex,
    String,
    Vec,
    birewrite,
    eq,
    f64,
    function,
    i64,
    i64Like,
    ne,
    relation,
    rewrite,
    rule,
    ruleset,
    set_,
    to_latex,
    union,
    var,
    vars_,
)


def test_latex_math_and_notebook_display():
    a, b, c = vars_("a b c", f64)
    rendered = to_latex((a + b) * c / (a - (b - c)))
    expected = r"\frac{\left(a + b\right) \cdot c}{a - \left(b - c\right)}"
    assert isinstance(rendered, Latex)
    assert str(rendered) == expected
    assert rendered._repr_latex_() == "$$" + expected + "$$"
    assert to_latex((-a) ** b) == r"\left(- a\right)^{b}"
    assert to_latex(abs(a - b)) == r"\left|a - b\right|"
    assert to_latex(var("v", Vec[i64])[1]) == r"v\left[1\right]"


def test_latex_escapes_names_and_literals():
    assert to_latex(var("x_1", i64)) == r"\mathrm{x\_1}"
    assert to_latex(String("cost $5 & 50%")) == r"\text{'cost \$5 \& 50\%'}"


def test_latex_modulo_and_nonfinite_literals():
    a, b, c = vars_("a b c", i64)
    assert to_latex((a * b) % c) == r"\left(a \cdot b\right) \bmod c"
    assert to_latex(f64(float("inf"))) == r"\infty"
    assert to_latex(f64(float("-inf")) ** 2) == r"\left(-\infty\right)^{2.0}"
    assert to_latex(f64(float("nan"))) == r"\mathrm{NaN}"


class Term(Expr):
    def __init__(self, value: i64Like) -> None: ...
    def __add__(self, other: Term) -> Term: ...
    def step(self) -> Term: ...


def test_latex_frozen_egraph_cycle():
    term = Term(1)
    graph = EGraph(union(term).with_(term.step()))
    rendered = to_latex(graph.freeze())
    assert to_latex(graph) == rendered
    assert r"e_{1} =" in rendered
    assert r"\operatorname{Term}\left(1\right)" in rendered
    assert r"e_{1}.\mathrm{step}\left(\right)" in rendered


@function
def score(term: Term) -> i64: ...


def test_latex_egraph_named_values_and_table_rows():
    term = Term(1)
    seen = relation("seen", Term)
    graph = EGraph(seen(term), set_(score(term)).to(i64(2)))
    graph.let("start", term)
    rendered = to_latex(graph)
    assert r"\operatorname{seen}\left(e_{1}\right)" in rendered
    assert r"\operatorname{score}\left(e_{1}\right) = 2" in rendered
    assert r"\mathrm{start} = e_{1}" in rendered


def test_latex_rules_and_deferred_rulesets():
    a, b = vars_("a b", Term)
    i, j = vars_("i j", i64)

    @ruleset
    def deferred(x: Term):
        yield rewrite(x + Term(0)).to(x)

    conditional = rewrite(a + b).to(a, eq(b).to(Term(0)))
    symmetric = birewrite(a + b).to(b + a)
    inference = rule(ne(i).to(j)).then(set_(score(Term(i))).to(j))

    assert to_latex(conditional) == r"\dfrac{b = \operatorname{Term}\left(0\right)}{a + b \to a}"
    assert to_latex(symmetric) == r"a + b \leftrightarrow b + a"
    assert to_latex(inference) == (
        r"\dfrac{i \ne j}{\operatorname{score}\left(\operatorname{Term}\left(i\right)\right) \gets j}"
    )
    assert to_latex(deferred | ruleset(conditional, symmetric)) == (
        r"\begin{gathered} x + \operatorname{Term}\left(0\right) \to x \\ "
        r"\dfrac{b = \operatorname{Term}\left(0\right)}{a + b \to a} \\ a + b \leftrightarrow b + a \end{gathered}"
    )

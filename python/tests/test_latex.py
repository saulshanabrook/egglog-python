# mypy: disable-error-code="empty-body"
from __future__ import annotations

from collections.abc import Callable

import pytest

from egglog import *


class Num(Expr):
    def __init__(self, value: i64Like) -> None: ...

    @classmethod
    def var(cls, name: StringLike) -> Num: ...

    def __add__(self, other: Num) -> Num: ...
    def __sub__(self, other: Num) -> Num: ...
    def __mul__(self, other: Num) -> Num: ...
    def __truediv__(self, other: Num) -> Num: ...
    def __floordiv__(self, other: Num) -> Num: ...
    def __pow__(self, other: Num) -> Num: ...
    def __neg__(self) -> Num: ...
    def __abs__(self) -> Num: ...
    def __le__(self, other: Num) -> Num: ...
    def __getitem__(self, index: i64Like) -> Num: ...

    @property
    def size(self) -> i64: ...

    def shifted(self, by: i64Like = 0) -> Num: ...


@function
def f(x: Num) -> Num: ...


@function
def cost_of(x: Num) -> i64: ...


is_const = relation("is_const", Num)

a, b, c = vars_("a b c", Num)
i, j = vars_("i j", i64)


def latex(obj: object) -> str:
    return str(to_latex(obj))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        pytest.param(a + b, "a + b", id="add"),
        pytest.param(a * b, r"a \cdot b", id="mul"),
        pytest.param(a / b, r"\frac{a}{b}", id="truediv"),
        pytest.param(a // b, r"\left\lfloor \frac{a}{b} \right\rfloor", id="floordiv"),
        pytest.param(a**b, "a^{b}", id="pow"),
        pytest.param(-a, "-a", id="neg"),
        pytest.param(abs(a), r"\left| a \right|", id="abs"),
        pytest.param(a <= b, r"a \leq b", id="le"),
        pytest.param(a[1], "a[1]", id="getitem"),
        pytest.param(a.shifted(), r"a.\operatorname{shifted}()", id="method-default-arg-dropped"),
        pytest.param(a.shifted(2), r"a.\operatorname{shifted}(2)", id="method"),
        pytest.param(f(a), "f(a)", id="function"),
        pytest.param(Num(1), r"\operatorname{Num}(1)", id="init"),
        pytest.param(Num.var("x"), r'\mathrm{Num.var}(\texttt{"}\mathtt{x}\texttt{"})', id="classmethod"),
    ],
)
def test_operators(expr: Num, expected: str) -> None:
    assert latex(expr) == expected


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        pytest.param(a * (b + c), r"a \cdot \left(b + c\right)", id="lower-prec-child"),
        pytest.param(a * b + c, r"a \cdot b + c", id="higher-prec-child"),
        pytest.param((a + b) + c, "a + b + c", id="left-assoc"),
        pytest.param(a + (b + c), r"a + \left(b + c\right)", id="right-nested"),
        pytest.param(a - (b - c), r"a - \left(b - c\right)", id="right-sub"),
        pytest.param((a + b) ** c, r"\left(a + b\right)^{c}", id="pow-base"),
        pytest.param(a ** (b + c), "a^{b + c}", id="pow-exponent"),
        pytest.param(-(a + b), r"-\left(a + b\right)", id="neg-sum"),
        pytest.param(a * -b, r"a \cdot \left(-b\right)", id="neg-operand"),
        pytest.param((a + b) / (b + c), r"\frac{a + b}{b + c}", id="frac-no-parens"),
        pytest.param((a + b)[1], r"\left(a + b\right)[1]", id="getitem-base"),
        pytest.param((a + b).size, r"\left(a + b\right).\mathrm{size}", id="property-base"),
    ],
)
def test_parentheses(expr: BaseExpr, expected: str) -> None:
    assert latex(expr) == expected


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        pytest.param(i64(3) + i64(-4) * i64(5), r"3 + \left(-4\right) \cdot 5", id="negative-int"),
        pytest.param(f64(1.5), "1.5", id="float"),
        pytest.param(Bool(True), r"\mathrm{True}", id="bool"),
        pytest.param(String("a_b {c}"), r'\texttt{"}\mathtt{a\_b\ \{c\}}\texttt{"}', id="escaped-string"),
        pytest.param(var("alpha", Num), r"\alpha", id="greek-var"),
        pytest.param(var("x1", Num), "x_{1}", id="subscript-var"),
        pytest.param(var("a_2", Num), "a_{2}", id="underscore-subscript-var"),
        pytest.param(var("total_x", Num), r"\mathit{total\_x}", id="long-var"),
    ],
)
def test_atoms(expr: BaseExpr, expected: str) -> None:
    assert latex(expr) == expected


def test_facts_and_actions() -> None:
    assert latex(eq(a).to(b + c)) == "a = b + c"
    assert latex(ne(a).to(b)) == r"a \neq b"
    assert latex(union(a).with_(b)) == "a = b"
    assert latex(set_(cost_of(a)).to(i64(2))) == r"\operatorname{cost\_of}(a) = 2"


def test_rewrites() -> None:
    assert latex(rewrite(a + b).to(b + a)) == r"a + b \to b + a"
    assert latex(birewrite(a * b).to(b * a)) == r"a \cdot b \leftrightarrow b \cdot a"
    assert latex(rewrite(a / a).to(Num(1), ne(a).to(Num(0)))) == (
        r"\dfrac{a \neq \operatorname{Num}(0)}{\frac{a}{a} \to \operatorname{Num}(1)}"
    )


def test_rule_is_inference() -> None:
    r = rule(eq(a).to(Num(i)), name="const").then(is_const(a), set_(cost_of(a)).to(i))
    assert latex(r) == (
        r"\dfrac{a = \operatorname{Num}(i)}{\operatorname{is\_const}(a) \quad \operatorname{cost\_of}(a) := i}"
        r" \quad \mathrm{const}"
    )


def test_ruleset_aligns_rewrites() -> None:
    rules = ruleset(rewrite(a + b).to(b + a), rewrite(Num(i) + Num(j)).to(Num(i + j)))
    assert latex(rules) == (
        "\\begin{aligned}\n"
        "a + b &\\to b + a \\\\\n"
        "\\operatorname{Num}(i) + \\operatorname{Num}(j) &\\to \\operatorname{Num}(i + j)\n"
        "\\end{aligned}"
    )


def test_ruleset_with_conditions_is_gathered() -> None:
    rules = ruleset(rewrite(a + b).to(b + a), rule(eq(a).to(Num(i))).then(is_const(a)))
    assert latex(rules) == (
        "\\begin{gathered}\n"
        "a + b \\to b + a \\\\[1ex]\n"
        "\\dfrac{a = \\operatorname{Num}(i)}{\\operatorname{is\\_const}(a)}\n"
        "\\end{gathered}"
    )


def test_ruleset_from_generator_and_combined() -> None:
    first = ruleset(name="first")

    @first.register
    def _(x: Num, y: Num):
        yield rewrite(x * y).to(y * x)

    second = ruleset(rewrite(a + b).to(b + a), name="second")
    assert latex(first) == r"x \cdot y \to y \cdot x"
    assert latex(first | second) == (
        "\\begin{aligned}\nx \\cdot y &\\to y \\cdot x \\\\\na + b &\\to b + a\n\\end{aligned}"
    )
    assert latex(ruleset()) == r"\varnothing"


def test_egraph_as_equalities() -> None:
    x = Num.var("x")
    egraph = EGraph()
    egraph.register(x + Num(1))
    egraph.run(ruleset(rewrite(a + b).to(b + a)))
    expected = (
        "\\begin{aligned}\n"
        '\\mathrm{Num.var}(\\texttt{"}\\mathtt{x}\\texttt{"}) + \\operatorname{Num}(1) &= '
        '\\operatorname{Num}(1) + \\mathrm{Num.var}(\\texttt{"}\\mathtt{x}\\texttt{"})\n'
        "\\end{aligned}"
    )
    assert latex(egraph) == expected
    assert latex(egraph.freeze()) == expected
    assert latex(EGraph()) == r"\varnothing"


def test_egraph_function_values() -> None:
    egraph = EGraph()
    egraph.register(set_(cost_of(Num(1))).to(i64(5)))
    assert latex(egraph) == "\\begin{aligned}\n\\operatorname{cost\\_of}(\\operatorname{Num}(1)) &= 5\n\\end{aligned}"


def test_egraph_let_binding() -> None:
    egraph = EGraph()
    egraph.let("expr", Num(1))
    assert latex(egraph) == "\\begin{aligned}\n\\mathit{expr} &= \\operatorname{Num}(1)\n\\end{aligned}"


def test_jupyter_display() -> None:
    view = to_latex(a + b)
    assert view._repr_latex_() == "$$\na + b\n$$"


def test_unsupported_type() -> None:
    with pytest.raises(TypeError, match="Cannot render int as LaTeX"):
        to_latex(1)  # type: ignore[arg-type]


def test_function_values() -> None:
    @function
    def apply_twice(fn: Callable[[Num], Num], x: Num) -> Num: ...

    assert latex(apply_twice(f, a)) == r"\operatorname{apply\_twice}(f, a)"
    assert latex(apply_twice(lambda y: y + b, a)) == r"\operatorname{apply\_twice}(\lambda y.\, y + b, a)"

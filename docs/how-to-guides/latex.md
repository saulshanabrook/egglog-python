---
file_format: mystnb
---

# Viewing Expressions, Rules, and E-graphs as LaTeX

{func}`egglog.to_latex` renders expressions, facts, rewrites, rulesets, and
e-graphs as LaTeX math. In Jupyter, the result is displayed as typeset math;
`str(...)` returns the raw LaTeX source so you can paste it into a paper or
slides.

This page walks through the basic equality saturation example and looks at each
piece as LaTeX.

```{code-cell} python
from __future__ import annotations

from egglog import *


class Num(Expr):
    def __init__(self, value: i64Like) -> None: ...

    @classmethod
    def var(cls, name: StringLike) -> Num: ...

    def __add__(self, other: Num) -> Num: ...

    def __mul__(self, other: Num) -> Num: ...


expr1 = Num(2) * (Num.var("x") + Num(3))
expr2 = Num(6) + Num(2) * Num.var("x")
```

## Expressions

Python operators are shown as math, so `*` becomes {math}`\cdot`, and parentheses
are only added where the structure of the term needs them:

```{code-cell} python
to_latex(expr1)
```

## Rulesets

Each rewrite is shown as an arrow, and a ruleset puts one rule on each line:

```{code-cell} python
a, b, c = vars_("a b c", Num)
i, j = vars_("i j", i64)

rules = ruleset(
    rewrite(a + b).to(b + a),
    rewrite(a * (b + c)).to((a * b) + (a * c)),
    rewrite(Num(i) + Num(j)).to(Num(i + j)),
    rewrite(Num(i) * Num(j)).to(Num(i * j)),
)
to_latex(rules)
```

Rewrites with conditions and rules are shown as inference rules, with the
conditions above the line and the conclusion below it:

```{code-cell} python
is_const = relation("is_const", Num)

to_latex(
    ruleset(
        rewrite(a * Num(1)).to(a),
        rewrite(a * b).to(b * a, ne(a).to(b)),
        rule(eq(a).to(Num(i))).then(is_const(a)),
    )
)
```

## E-graphs

After running the rules, the e-graph is shown as the set of equalities it has
discovered. Each line is one e-class, using the same terms that
{meth}`egglog.EGraph.freeze` would replay:

```{code-cell} python
egraph = EGraph()
egraph.register(expr1, expr2)
egraph.run(rules * 10)
to_latex(egraph)
```

The two starting expressions are now in the same e-class:

```{code-cell} python
egraph.check(expr1 == expr2)
to_latex(expr1 == expr2)
```

## Getting the LaTeX source

Use `str` to get the LaTeX source without the `$$` delimiters:

```{code-cell} python
print(to_latex(rewrite(a + b).to(b + a)))
```

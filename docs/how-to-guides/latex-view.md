---
file_format: mystnb
---

# View equality saturation as LaTeX

The [basic equality saturation example](https://github.com/egraphs-good/egglog-python/blob/main/python/egglog/examples/eqsat_basic.py)
expands `2 * (x + 3)` and folds constants until the original expression and
`6 + 2 * x` belong to the same equivalence class.

In Jupyter, put `to_latex(...)` at the end of a cell to show the expression
with standard math operators.

```{code-cell} python
from egglog import to_latex
from egglog.examples.eqsat_basic import egraph, expr1, rules

to_latex(expr1)
```

Render the ruleset to see the rewrite patterns and their replacements.

```{code-cell} python
to_latex(rules)
```

Importing the example runs equality saturation. Render the resulting e-graph to
see the terms in each equivalence class. Labels such as `e_1` refer to classes
and can appear on either side of an equality.

```{code-cell} python
to_latex(egraph)
```

Use `str(to_latex(expr1))` to copy the raw LaTeX math source.

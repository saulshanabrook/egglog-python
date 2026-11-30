"""
LaTeX rendering for expressions, facts, rules, rulesets and e-graphs.

This is a read-only *view*: unlike :mod:`egglog.pretty`, the output is meant
for humans (notebooks, papers and slides) and is not meant to be parsed back
into Python.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, assert_never

import cloudpickle

from .declarations import *
from .egraph import Action, EGraph, Fact, FrozenEGraph, RewriteOrRule, Ruleset, UnstableCombinedRuleset
from .runtime import RuntimeExpr

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .egraph import BaseExpr

__all__ = ["LatexView", "to_latex"]


@dataclass(frozen=True)
class LatexView:
    """
    A LaTeX rendering of an egglog object, created by :func:`to_latex`.

    In Jupyter it is displayed as typeset math. Use ``str(...)`` to get the raw
    LaTeX source (without ``$$`` delimiters), for example to paste into a paper.
    """

    source: str

    def __str__(self) -> str:
        return self.source

    def _repr_latex_(self) -> str:
        return f"$$\n{self.source}\n$$"


def to_latex(
    obj: BaseExpr | Fact | Action | RewriteOrRule | Ruleset | UnstableCombinedRuleset | EGraph | FrozenEGraph,
) -> LatexView:
    r"""
    Render an egglog object as LaTeX math.

    - Expressions are rendered as terms, with Python operators such as ``+``,
      ``*``, ``/`` and ``**`` rendered as math (``+``, ``\cdot``, ``\frac``
      and superscripts).
    - Facts and actions are rendered as equalities and assignments.
    - Rewrites are rendered as arrows. Rewrites with conditions and rules are
      rendered as inference rules, with the conditions above the line.
    - Rulesets are rendered as one rule per line.
    - E-graphs are rendered as a set of equalities between terms, based on
      :meth:`EGraph.freeze <egglog.EGraph.freeze>`.

    >>> from egglog import *
    >>> class Num(Expr):
    ...     def __init__(self, value: i64Like) -> None: ...
    ...     def __add__(self, other: Num) -> Num: ...
    >>> str(to_latex(Num(1) + Num(2)))
    '\\operatorname{Num}(1) + \\operatorname{Num}(2)'
    """
    match obj:
        case RuntimeExpr():
            source = _Renderer(obj.__egg_decls__).expr(obj.__egg_typed_expr__.expr)
        case Fact():
            source = _Renderer(obj.__egg_decls__).fact(obj.fact)
        case Action():
            source = _Renderer(obj.__egg_decls__).action(obj.action)
        case RewriteOrRule():
            source = _rules_latex(obj.__egg_decls__, [obj.decl])
        case Ruleset() | UnstableCombinedRuleset():
            # Accessing the declarations evaluates any deferred rule generators
            decls = obj.__egg_decls__
            source = _rules_latex(decls, _ruleset_rules(decls, obj.__egg_ident__))
        case EGraph():
            frozen = obj.freeze()
            source = _egraph_latex(frozen.__egg_decls__, frozen.decl)
        case FrozenEGraph():
            source = _egraph_latex(obj.__egg_decls__, obj.decl)
        case _:
            msg = f"Cannot render {type(obj).__name__} as LaTeX"
            raise TypeError(msg)
    return LatexView(source)


##
# Containers
##

EMPTY = r"\varnothing"
ROW_SEP = " \\\\\n"


def _ruleset_rules(decls: Declarations, ident: Ident) -> list[RewriteOrRuleDecl]:
    match decls._rulesets[ident]:
        case RulesetDecl(rules):
            return list(rules)
        case CombinedRulesetDecl(rulesets):
            return [r for sub in rulesets for r in _ruleset_rules(decls, sub)]
        case _ as never:
            assert_never(never)


def _rules_latex(decls: Declarations, rules: Iterable[RewriteOrRuleDecl]) -> str:
    renderer = _Renderer(decls)
    rows = [renderer.rule(r) for r in rules if not isinstance(r, DefaultRewriteDecl)]
    if not rows:
        return EMPTY
    if len(rows) == 1:
        lhs, rhs = rows[0]
        return f"{lhs} {rhs}".rstrip()
    # Align plain rewrites on their arrows, otherwise center each rule
    if all(rhs for _, rhs in rows):
        body = ROW_SEP.join(f"{lhs} &{rhs}" for lhs, rhs in rows)
        return f"\\begin{{aligned}}\n{body}\n\\end{{aligned}}"
    body = " \\\\[1ex]\n".join(f"{lhs} {rhs}".rstrip() for lhs, rhs in rows)
    return f"\\begin{{gathered}}\n{body}\n\\end{{gathered}}"


def _egraph_latex(decls: Declarations, egraph: EGraphDecl) -> str:
    """
    Render an e-graph as one row per e-class equality, function value, cost or
    standalone term, using the same grounded terms that ``freeze()`` replays.
    """
    renderer = _Renderer(decls)
    rows: list[tuple[str, list[str]]] = []
    last_union_lhs: ExprDecl | None = None
    for action in egraph.to_actions:
        match action:
            case UnionDecl(_, lhs, rhs):
                if last_union_lhs == lhs:
                    rows[-1][1].append(renderer.expr(rhs))
                else:
                    rows.append((renderer.expr(lhs), [renderer.expr(rhs)]))
                last_union_lhs = lhs
                continue
            case SetDecl(_, call, rhs):
                rows.append((renderer.expr(call), [renderer.expr(rhs)]))
            case LetDecl(name, typed_expr):
                rows.append((_var(name), [renderer.expr(typed_expr.expr)]))
            case SetCostDecl(_, call, cost):
                rows.append((f"\\operatorname{{cost}}({renderer.expr(call)})", [renderer.expr(cost)]))
            case _:
                rows.append((renderer.action(action), []))
        last_union_lhs = None
    if not rows:
        return EMPTY
    body = ROW_SEP.join(f"{lhs} &= {' = '.join(rhs)}" if rhs else lhs for lhs, rhs in rows)
    return f"\\begin{{aligned}}\n{body}\n\\end{{aligned}}"


##
# Terms
##

# Precedence levels, higher binds tighter
LOWEST = 0
CMP = 20
OR = 30
XOR = 35
AND = 40
SHIFT = 45
ADD = 50
MUL = 60
FRAC = 65
POW = 80
ATOM = 100

# method name -> (operator, precedence)
INFIX_METHODS: dict[str, tuple[str, int]] = {
    "__lt__": ("<", CMP),
    "__le__": (r"\leq", CMP),
    "__eq__": (r"\mathrel{==}", CMP),
    "__ne__": (r"\neq", CMP),
    "__gt__": (">", CMP),
    "__ge__": (r"\geq", CMP),
    "__add__": ("+", ADD),
    "__sub__": ("-", ADD),
    "__mul__": (r"\cdot", MUL),
    "__matmul__": (r"\mathbin{@}", MUL),
    "__mod__": (r"\bmod", MUL),
    "__lshift__": (r"\ll", SHIFT),
    "__rshift__": (r"\gg", SHIFT),
    "__and__": (r"\mathbin{\&}", AND),
    "__xor__": (r"\oplus", XOR),
    "__or__": (r"\mathbin{|}", OR),
}
NON_ASSOCIATIVE = {CMP}

# Builtin `!=` has no callable declaration
NE_REF = FunctionRef(Ident.builtin("!="))

PREFIX_METHODS = {
    "__neg__": "-",
    "__pos__": "+",
    "__invert__": r"\mathord{\sim}",
}

# method name -> (left delimiter, right delimiter)
DELIMITED_METHODS = {
    "__abs__": (r"\left|", r"\right|"),
    "__floor__": (r"\left\lfloor", r"\right\rfloor"),
    "__ceil__": (r"\left\lceil", r"\right\rceil"),
}

GREEK = {
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu", "nu",
    "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
    "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega",
}  # fmt: skip

_ESCAPES = {
    "\\": r"\backslash{}",
    "{": r"\{",
    "}": r"\}",
    "_": r"\_",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "^": r"\hat{}",
    "~": r"\sim{}",
    " ": r"\ ",
}


def _escape(s: str) -> str:
    r"""
    Escape a string so it can be placed inside a math mode font command like ``\mathtt{...}``.
    """
    return "".join(_ESCAPES.get(c, c) for c in s)


_SUBSCRIPT_RE = re.compile(r"^([A-Za-z]+?)_?(\d+)$")


def _var(name: str) -> str:
    """
    Render a variable name: single letters and greek names as symbols, trailing digits as subscripts.
    """
    # Global let bindings are stored with egglog's `$` prefix
    name = name.removeprefix("$")
    if name in GREEK:
        return f"\\{name}"
    if len(name) == 1 and name.isascii() and name.isalpha():
        return name
    if match := _SUBSCRIPT_RE.match(name):
        return f"{_var(match.group(1))}_{{{match.group(2)}}}"
    return f"\\mathit{{{_escape(name)}}}"


def _fn_name(name: str) -> str:
    if len(name) == 1 and name.isascii() and name.isalpha():
        return name
    return f"\\operatorname{{{_escape(name)}}}"


def _dotted_name(class_name: str, name: str) -> str:
    # `\operatorname` adds space after a `.`, so use `\mathrm` for `Class.name`
    return f"\\mathrm{{{_escape(class_name)}.{_escape(name)}}}"


def _paren(s: str) -> str:
    return f"\\left({s}\\right)"


@dataclass
class _Renderer:
    decls: Declarations

    def rule(self, decl: RewriteOrRuleDecl) -> tuple[str, str]:
        """
        Render a rule, returning the left hand side and, for unconditional rewrites, the arrow and the right hand side,
        so that rulesets can align on the arrows.
        """
        match decl:
            case RewriteDecl(_, lhs, rhs, conditions) | BiRewriteDecl(_, lhs, rhs, conditions):
                arrow = r"\leftrightarrow" if isinstance(decl, BiRewriteDecl) else r"\to"
                lhs_str, rhs_str = self.expr(lhs), f"{arrow} {self.expr(rhs)}"
                if isinstance(decl, RewriteDecl) and decl.subsume:
                    rhs_str += r" \quad \mathrm{subsume}"
                if not conditions:
                    return lhs_str, rhs_str
                return self._inference(map(self.fact, conditions), [f"{lhs_str} {rhs_str}"]), ""
            case RuleDecl(head, body, name, _, _):
                rendered = self._inference(map(self.fact, body), [self.action(a, assign=":=") for a in head])
                if name:
                    rendered += f" \\quad \\mathrm{{{_escape(name)}}}"
                return rendered, ""
            case DefaultRewriteDecl():
                msg = "default rewrites are not rendered"
                raise TypeError(msg)
            case _:
                assert_never(decl)

    def _inference(self, premises: Iterable[str], conclusions: Iterable[str]) -> str:
        return f"\\dfrac{{{r' \quad '.join(premises)}}}{{{r' \quad '.join(conclusions)}}}"

    def fact(self, decl: FactDecl) -> str:
        match decl:
            case EqDecl(_, left, right):
                return f"{self.expr(left)} = {self.expr(right)}"
            case ExprFactDecl(typed_expr):
                return self.expr(typed_expr.expr)
            case _:
                assert_never(decl)

    def action(self, decl: ActionDecl, assign: str = "=") -> str:  # noqa: PLR0911
        match decl:
            case UnionDecl(_, lhs, rhs):
                return f"{self.expr(lhs)} = {self.expr(rhs)}"
            case SetDecl(_, call, rhs):
                return f"{self.expr(call)} {assign} {self.expr(rhs)}"
            case LetDecl(name, typed_expr):
                return f"{_var(name)} {assign} {self.expr(typed_expr.expr)}"
            case ExprActionDecl(typed_expr):
                return self.expr(typed_expr.expr)
            case ChangeDecl(_, call, change):
                return f"\\operatorname{{{change}}}({self.expr(call)})"
            case SetCostDecl(_, call, cost):
                return f"\\operatorname{{cost}}({self.expr(call)}) {assign} {self.expr(cost)}"
            case PanicDecl(msg):
                return f"\\operatorname{{panic}}({_string(msg)})"
            case _:
                assert_never(decl)

    def expr(self, decl: ExprDecl, min_prec: int = LOWEST) -> str:
        """
        Render an expression, adding parentheses if it binds looser than `min_prec`.
        """
        s, prec = self._expr(decl)
        return _paren(s) if prec < min_prec else s

    def _expr(self, decl: ExprDecl) -> tuple[str, int]:  # noqa: PLR0911
        match decl:
            case LitDecl(value):
                return _lit(value)
            case UnboundVarDecl(name) | LetRefDecl(name):
                return _var(name), ATOM
            case CallDecl(ref, args, _):
                return self._call(ref, [a.expr for a in self._trim_defaults(ref, args)])
            case PartialCallDecl(CallDecl(ref, args, _)):
                return self._partial(ref, [a.expr for a in args])
            case PyObjectDecl(pickled):
                return f"\\mathtt{{{_escape(repr(cloudpickle.loads(pickled)))}}}", ATOM
            case GetCostDecl(ref, args):
                return f"\\operatorname{{cost}}({self.expr(CallDecl(ref, args))})", ATOM
            case ValueDecl(value):
                return f"\\langle \\mathtt{{{_escape(str(value))}}} \\rangle", ATOM
            case DummyDecl():
                return r"\cdot", ATOM
            case _:
                assert_never(decl)

    def _trim_defaults(self, ref: CallableRef, args: tuple[TypedExprDecl, ...]) -> tuple[TypedExprDecl, ...]:
        """
        Drop trailing arguments equal to their defaults, like the Python pretty printer does.
        """
        if ref == NE_REF:
            return args
        signature = self.decls.get_callable_decl(ref).signature
        if not isinstance(signature, FunctionSignature) or signature.var_arg_type:
            return args
        n = len(args)
        for arg, default in zip(reversed(args), reversed(signature.arg_defaults), strict=True):
            if arg.expr != default:
                break
            n -= 1
        return args[:n]

    def _args(self, args: Iterable[ExprDecl]) -> str:
        return "(" + ", ".join(self.expr(a) for a in args) + ")"

    def _call(self, ref: CallableRef, args: list[ExprDecl]) -> tuple[str, int]:  # noqa: PLR0911
        match ref:
            case _ if ref == NE_REF:
                return f"{self.expr(args[0], CMP + 1)} \\neq {self.expr(args[1], CMP + 1)}", CMP
            case FunctionRef(Ident(name)):
                return _fn_name(name) + self._args(args), ATOM
            case ConstantRef(Ident(name)):
                return _var(name), ATOM
            case ClassVariableRef(Ident(class_name), var_name):
                return _dotted_name(class_name, var_name), ATOM
            case InitRef(Ident(class_name)):
                return _fn_name(class_name) + self._args(args), ATOM
            case ClassMethodRef(Ident(class_name), method_name):
                return _dotted_name(class_name, method_name) + self._args(args), ATOM
            case PropertyRef(_, property_name):
                return f"{self.expr(args[0], ATOM)}.\\mathrm{{{_escape(property_name)}}}", ATOM
            case UnnamedFunctionRef():
                return _paren(self._lambda(ref, [])) + self._args(args), ATOM
            case MethodRef(_, method_name):
                return self._method(method_name, args)
            case _:
                assert_never(ref)

    def _method(self, name: str, args: list[ExprDecl]) -> tuple[str, int]:  # noqa: PLR0911
        slf, *rest = args
        if name in INFIX_METHODS and len(rest) == 1:
            op, prec = INFIX_METHODS[name]
            right_prec = prec + 1
            left_prec = right_prec if prec in NON_ASSOCIATIVE else prec
            return f"{self.expr(slf, left_prec)} {op} {self.expr(rest[0], right_prec)}", prec
        match name, rest:
            case "__truediv__", [other]:
                return f"\\frac{{{self.expr(slf)}}}{{{self.expr(other)}}}", FRAC
            case "__floordiv__", [other]:
                return f"\\left\\lfloor \\frac{{{self.expr(slf)}}}{{{self.expr(other)}}} \\right\\rfloor", ATOM
            case "__pow__", [other]:
                return f"{self.expr(slf, ATOM)}^{{{self.expr(other)}}}", POW
            case _, [] if name in PREFIX_METHODS:
                return f"{PREFIX_METHODS[name]}{self.expr(slf, POW)}", ADD
            case _, [] if name in DELIMITED_METHODS:
                left, right = DELIMITED_METHODS[name]
                return f"{left} {self.expr(slf)} {right}", ATOM
            case "__getitem__", [index]:
                return f"{self.expr(slf, ATOM)}[{self.expr(index)}]", ATOM
            case "__call__", _:
                return self.expr(slf, ATOM) + self._args(rest), ATOM
            case "__getattr__", [LitDecl(str(attr))]:
                return f"{self.expr(slf, ATOM)}.\\mathrm{{{_escape(attr)}}}", ATOM
            case _:
                method = name.strip("_") if name.startswith("__") and name.endswith("__") else name
                return f"{self.expr(slf, ATOM)}.{_fn_name(method)}{self._args(rest)}", ATOM

    def _partial(self, ref: CallableRef, args: list[ExprDecl]) -> tuple[str, int]:
        match ref:
            case UnnamedFunctionRef():
                return self._lambda(ref, args), LOWEST
            case FunctionRef(Ident(name)) | InitRef(Ident(name)):
                fn = _fn_name(name)
            case (
                ClassMethodRef(Ident(class_name), name)
                | MethodRef(Ident(class_name), name)
                | PropertyRef(Ident(class_name), name)
            ):
                fn = _dotted_name(class_name, name)
            case ConstantRef() | ClassVariableRef():
                msg = "Constants and class variables are not callable"
                raise TypeError(msg)
            case _:
                assert_never(ref)
        if not args:
            return fn, ATOM
        return f"\\operatorname{{partial}}({', '.join([fn, *map(self.expr, args)])})", ATOM

    def _lambda(self, fn: UnnamedFunctionRef, args: list[ExprDecl]) -> str:
        """
        Render the body of a lambda, substituting the partially applied args.
        """
        replacements = {var: TypedExprDecl(var.tp, a) for var, a in zip(fn.args, args, strict=False)}
        body = replace_typed_expr(fn.res, replacements)
        params = ", ".join(self.expr(a.expr) for a in fn.args[len(args) :])
        return f"\\lambda {params}.\\, {self.expr(body.expr)}" if params else self.expr(body.expr)


# `"` in math mode renders as a closing quote or double prime, so use text mode for the delimiters only
QUOTE = r'\texttt{"}'


def _string(s: str) -> str:
    return f"{QUOTE}\\mathtt{{{_escape(s)}}}{QUOTE}"


def _lit(value: LitType) -> tuple[str, int]:  # noqa: PLR0911
    match value:
        case None:
            return "()", ATOM
        case bool(b):
            return f"\\mathrm{{{b}}}", ATOM
        case int(i):
            return str(i), ATOM if i >= 0 else ADD
        case float(f):
            if math.isnan(f):
                return r"\mathrm{NaN}", ATOM
            if math.isinf(f):
                return (r"\infty", ATOM) if f > 0 else (r"-\infty", ADD)
            return repr(f), ATOM if f >= 0 else ADD
        case str(s):
            return _string(s), ATOM
        case _:
            assert_never(value)

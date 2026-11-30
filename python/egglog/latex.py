"""LaTeX views of Egglog declarations."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, assert_never

from .declarations import *
from .egraph import Action, EGraph, Fact, FrozenEGraph, RewriteOrRule, Ruleset, UnstableCombinedRuleset
from .pretty import BINARY_METHODS, NAMED_UNARY_METHODS, UNARY_METHODS
from .runtime import RuntimeExpr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from .bindings import Value
    from .egraph import BaseExpr

__all__ = ["Latex", "to_latex"]


class Latex(str):
    """LaTeX math source that displays as an equation in Jupyter."""

    __slots__ = ()

    def _repr_latex_(self) -> str:
        return "$$" + self + "$$"


def to_latex(
    obj: BaseExpr | EGraph | FrozenEGraph | RewriteOrRule | Ruleset | UnstableCombinedRuleset | Action | Fact,
) -> Latex:
    """Render an Egglog object as LaTeX math source, with rich display in Jupyter."""
    renderer = _Renderer()
    if isinstance(obj, RuntimeExpr):
        return Latex(renderer.expr(obj.__egg_typed_expr__.expr))
    if isinstance(obj, EGraph):
        obj = obj.freeze()
    if isinstance(obj, FrozenEGraph):
        return Latex(renderer.egraph(obj.decl))
    if isinstance(obj, (Ruleset, UnstableCombinedRuleset)):
        decls = obj.__egg_decls__
        return Latex(_gather(renderer.rule(r) for r in _rules(decls, obj.__egg_ident__)))
    if isinstance(obj, RewriteOrRule):
        return Latex(renderer.rule(obj.decl))
    if isinstance(obj, Action):
        return Latex(renderer.action(obj.action))
    if isinstance(obj, Fact):
        return Latex(renderer.fact(obj.fact))
    msg = f"Cannot render {type(obj).__name__} as Egglog LaTeX"
    raise TypeError(msg)


_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "_": r"\_",
    "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}",
}


def _escape(text: str) -> str:
    return "".join(_ESCAPES.get(char, char) for char in text)


def _name(name: str) -> str:
    return name if len(name) == 1 and name.isascii() and name.isalpha() else rf"\mathrm{{{_escape(name)}}}"


def _call(name: str, *args: str) -> str:
    return rf"{name}\left({', '.join(args)}\right)"


def _gather(rows: Iterable[str]) -> str:
    content = r" \\ ".join(rows)
    return rf"\begin{{gathered}} {content} \end{{gathered}}" if content else r"\varnothing"


def _rules(decls: Declarations, ident: Ident) -> Iterator[RewriteDecl | BiRewriteDecl | RuleDecl]:
    match decls._rulesets[ident]:
        case CombinedRulesetDecl(rulesets):
            for ruleset in rulesets:
                yield from _rules(decls, ruleset)
        case RulesetDecl(rules):
            yield from (rule for rule in rules if not isinstance(rule, DefaultRewriteDecl))


# Larger values bind more tightly. Structured operators such as fractions
# delimit their own operands.
_COMPARISON = 1
_SUM = 6
_PRODUCT = 7
_UNARY = 8
_POWER = 9
_ATOM = 10
_BINARY = {
    "__or__": (r"\mathbin{|}", 2),
    "__xor__": (r"\veebar", 3),
    "__and__": (r"\mathbin{\&}", 4),
    "__lshift__": (r"\ll", 5),
    "__rshift__": (r"\gg", 5),
    "__add__": (BINARY_METHODS["__add__"], _SUM),
    "__sub__": (BINARY_METHODS["__sub__"], _SUM),
    "__mul__": (r"\cdot", _PRODUCT),
    "__matmul__": (BINARY_METHODS["__matmul__"], _PRODUCT),
    "__mod__": (r"\bmod", _PRODUCT),
    "__eq__": ("=", _COMPARISON),
    "__ne__": (r"\ne", _COMPARISON),
    "__lt__": (BINARY_METHODS["__lt__"], _COMPARISON),
    "__le__": (r"\le", _COMPARISON),
    "__gt__": (BINARY_METHODS["__gt__"], _COMPARISON),
    "__ge__": (r"\ge", _COMPARISON),
}


@dataclass
class _Renderer:
    class_names: dict[Value, str] = field(default_factory=dict)

    def expr(self, decl: ExprDecl, min_precedence: int = 0) -> str:
        rendered, precedence = self._expr(decl)
        return rf"\left({rendered}\right)" if precedence < min_precedence else rendered

    def _expr(self, decl: ExprDecl) -> tuple[str, int]:  # noqa: C901, PLR0911, PLR0912
        match decl:
            case UnboundVarDecl(name) | LetRefDecl(name):
                return _name(name), _ATOM
            case LitDecl(str(value)):
                return rf"\text{{{_escape(repr(value))}}}", _ATOM
            case LitDecl(None):
                return r"\mathrm{Unit}", _ATOM
            case LitDecl(bool(value)):
                return _name(str(value)), _ATOM
            case LitDecl(float(value)) if not math.isfinite(value):
                if math.isnan(value):
                    return r"\mathrm{NaN}", _ATOM
                return (r"-\infty", _UNARY) if value < 0 else (r"\infty", _ATOM)
            case LitDecl(value):
                rendered = str(value)
                return rendered, _UNARY if rendered.startswith("-") else _ATOM
            case CallDecl(MethodRef(_, method), args) if (operator := self.operator(method, args)) is not None:
                return operator
            case CallDecl(FunctionRef(ident), args) if ident == Ident.builtin("!="):
                operator = self.operator("__ne__", args)
                assert operator is not None
                return operator
            case CallDecl() as call:
                return self.call(call), _ATOM
            case PartialCallDecl(call):
                return _call(r"\operatorname{partial}", self.call(call, partial=True)), _ATOM
            case GetCostDecl(ref, args):
                return _call(r"\operatorname{cost}", self.expr(CallDecl(ref, args))), _ATOM
            case ValueDecl(value):
                if value in self.class_names:
                    return self.class_names[value], _ATOM
                return _call(r"\operatorname{value}", rf"\text{{{_escape(str(value))}}}"), _ATOM
            case PyObjectDecl():
                return r"\mathrm{PyObject}", _ATOM
            case DummyDecl():
                return r"\text{placeholder}", _ATOM
        assert_never(decl)

    def operator(self, method: str, args: tuple[TypedExprDecl, ...]) -> tuple[str, int] | None:  # noqa: C901, PLR0911
        if len(args) == 1:
            (arg,) = args
            if method in UNARY_METHODS:
                symbol = r"\sim" if method == "__invert__" else UNARY_METHODS[method]
                return f"{symbol} {self.expr(arg.expr, _UNARY + 1)}", _UNARY
            if method == "__abs__":
                return rf"\left|{self.expr(arg.expr)}\right|", _ATOM
            if method in NAMED_UNARY_METHODS:
                return _call(rf"\operatorname{{{NAMED_UNARY_METHODS[method]}}}", self.expr(arg.expr)), _ATOM
        if len(args) == 2:
            left, right = (arg.expr for arg in args)
            match method:
                case "__pow__":
                    return rf"{self.expr(left, _POWER + 1)}^{{{self.expr(right)}}}", _POWER
                case "__truediv__":
                    return rf"\frac{{{self.expr(left)}}}{{{self.expr(right)}}}", _ATOM
                case "__floordiv__":
                    return rf"\left\lfloor\frac{{{self.expr(left)}}}{{{self.expr(right)}}}\right\rfloor", _ATOM
                case "__getitem__":
                    return rf"{self.expr(left, _ATOM)}\left[{self.expr(right)}\right]", _ATOM
                case _ if method in _BINARY:
                    symbol, precedence = _BINARY[method]
                    lhs = self.expr(left, precedence + (precedence == _COMPARISON or method == "__mod__"))
                    rhs = self.expr(right, precedence + 1)
                    return f"{lhs} {symbol} {rhs}", precedence
        return None

    def call(self, decl: CallDecl, *, partial: bool = False) -> str:  # noqa: C901, PLR0912
        ref, args, type_params = decl.callable, decl.args, decl.bound_tp_params
        match ref:
            case ConstantRef(ident):
                return _name(ident.name)
            case ClassVariableRef(ident, name):
                return _name(f"{ident.name}.{name}")
            case FunctionRef(ident):
                name = rf"\operatorname{{{_escape(ident.name)}}}"
            case InitRef(ident) | ClassMethodRef(ident, _):
                class_name = _escape(ident.name)
                if type_params:
                    class_name += "[" + ", ".join(_escape(str(tp)) for tp in type_params) + "]"
                if isinstance(ref, ClassMethodRef):
                    class_name += "." + _escape(ref.method_name)
                name = rf"\operatorname{{{class_name}}}"
            case MethodRef(ident, method) | PropertyRef(ident, method):
                if partial:
                    name = rf"\operatorname{{{_escape(f'{ident.name}.{method}')}}}"
                else:
                    receiver, *rest = args
                    name = self.expr(receiver.expr, _ATOM)
                    if method != "__call__" or isinstance(ref, PropertyRef):
                        name += rf".\mathrm{{{_escape(method)}}}"
                    if isinstance(ref, PropertyRef):
                        return name
                    args = tuple(rest)
            case UnnamedFunctionRef(params, result):
                param_list = ", ".join(self.expr(param.expr) for param in params)
                name = rf"\left({param_list} \mapsto {self.expr(result.expr)}\right)"
            case _:
                assert_never(ref)
        if partial and not args:
            return name
        return _call(name, *(self.expr(arg.expr) for arg in args))

    def fact(self, decl: FactDecl) -> str:
        match decl:
            case EqDecl(_, lhs, rhs):
                return f"{self.expr(lhs, _COMPARISON + 1)} = {self.expr(rhs, _COMPARISON + 1)}"
            case ExprFactDecl(expr):
                return self.expr(expr.expr)
        assert_never(decl)

    def action(self, decl: ActionDecl) -> str:  # noqa: PLR0911
        match decl:
            case LetDecl(name, value):
                return rf"{_name(name)} \gets {self.expr(value.expr)}"
            case SetDecl(_, call, value):
                return rf"{self.expr(call)} \gets {self.expr(value)}"
            case ExprActionDecl(expr):
                return self.expr(expr.expr)
            case UnionDecl(_, lhs, rhs):
                return f"{self.expr(lhs, _COMPARISON + 1)} = {self.expr(rhs, _COMPARISON + 1)}"
            case ChangeDecl(_, call, change):
                return _call(rf"\operatorname{{{change}}}", self.expr(call))
            case PanicDecl(message):
                return _call(r"\operatorname{panic}", self.expr(LitDecl(message)))
            case SetCostDecl(_, call, cost):
                return rf"{_call(r'\operatorname{cost}', self.expr(call))} \gets {self.expr(cost)}"
        assert_never(decl)

    def rule(self, decl: RewriteOrRuleDecl) -> str:
        match decl:
            case RewriteDecl(_, lhs, rhs, conditions) | BiRewriteDecl(_, lhs, rhs, conditions):
                arrow = r"\to" if isinstance(decl, RewriteDecl) else r"\leftrightarrow"
                conclusion = f"{self.expr(lhs)} {arrow} {self.expr(rhs)}"
                if not conditions:
                    return conclusion
            case RuleDecl(head, conditions, _):
                conclusion = r",\quad ".join(map(self.action, head)) or r"\top"
            case DefaultRewriteDecl():
                msg = "Implicit rewrites have no standalone LaTeX view"
                raise TypeError(msg)
            case _:
                assert_never(decl)
        premises = r",\quad ".join(map(self.fact, conditions)) or r"\top"
        return rf"\dfrac{{{premises}}}{{{conclusion}}}"

    def egraph(self, decl: EGraphDecl) -> str:
        self.class_names = {value: f"e_{{{i}}}" for i, value in enumerate(decl.e_classes, start=1)}
        rows = [
            " = ".join([self.class_names[value], *(self.expr(call) for call in calls)])
            for value, (_, calls) in decl.e_classes.items()
        ]
        rows.extend(f"{self.expr(call)} = {self.expr(value.expr)}" for call, value in decl.sets.items())
        rows.extend(
            f"{_name(name.removeprefix('$'))} = {self.expr(value.expr)}" for name, value in decl.let_bindings.items()
        )
        rows.extend(self.expr(expr.expr) for expr in decl.expr_actions)
        return _gather(rows)

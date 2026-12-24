"""Shared, hash-consed Boolean evidence DAG; no probability interpretation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Expr:
    arena: "Provenance"
    index: int


class Provenance:
    def __init__(self, max_nodes=100_000, max_edges=500_000):
        if type(max_nodes) is not int or max_nodes < 2:
            raise ValueError("DAG node cap must be at least two")
        if type(max_edges) is not int or max_edges < 0:
            raise ValueError("DAG edge cap must be nonnegative")
        self.max_nodes = max_nodes
        self.max_edges = max_edges
        self._edge_count = 0
        self._nodes = []
        self._interned = {}
        self.false = self._intern(("false", ()))
        self.true = self._intern(("true", ()))

    @property
    def node_count(self):
        return len(self._nodes)

    def _intern(self, node):
        if node not in self._interned:
            if len(self._nodes) >= self.max_nodes:
                raise ValueError("Provenance DAG node cap exceeded")
            cost = len(node[1]) if node[0] in ("or", "and") else 0
            if self._edge_count + cost > self.max_edges:
                raise ValueError("Provenance DAG edge cap exceeded")
            self._interned[node] = len(self._nodes)
            self._nodes.append(node)
            self._edge_count += cost
        return Expr(self, self._interned[node])

    def _check(self, expr):
        if not isinstance(expr, Expr) or expr.arena is not self:
            raise ValueError("Expression belongs to a different provenance arena")
        if type(expr.index) is not int or not 0 <= expr.index < len(self._nodes):
            raise ValueError("Invalid provenance node")

    def token(self, name):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Evidence token must be a nonblank string")
        return self._intern(("token", name))

    def _combine(self, op, expressions):
        neutral, absorbing = (self.false, self.true) if op == "or" else (self.true, self.false)
        children = set()
        for expression in expressions:
            self._check(expression)
        for expression in expressions:
            if expression == absorbing:
                return absorbing
            if expression == neutral:
                continue
            kind, args = self._nodes[expression.index]
            children.update(args if kind == op else (expression.index,))
        if not children:
            return neutral
        if len(children) == 1:
            return Expr(self, next(iter(children)))
        return self._intern((op, tuple(sorted(children))))

    def either(self, *expressions):
        return self._combine("or", expressions)

    def both(self, *expressions):
        return self._combine("and", expressions)

    def _reachable(self, root):
        self._check(root)
        seen, pending = set(), [root.index]
        while pending:
            index = pending.pop()
            if index not in seen:
                seen.add(index)
                kind, args = self._nodes[index]
                if kind in ("or", "and"):
                    pending.extend(args)
        return sorted(seen)

    def evaluate(self, root, assignment=None):
        """Unspecified evidence tokens are present; values must be actual bools."""
        assignment = {} if assignment is None else assignment
        if any(type(value) is not bool for value in assignment.values()):
            raise ValueError("Evidence assignments must be Boolean, never probabilities")
        values = {}
        for index in self._reachable(root):
            kind, args = self._nodes[index]
            if kind == "token":
                values[index] = assignment.get(args, True)
            elif kind in ("true", "false"):
                values[index] = kind == "true"
            else:
                operation = any if kind == "or" else all
                values[index] = operation(values[child] for child in args)
        return values[root.index]

    def evaluate_all(self, assignment=None):
        """Linear topological evaluation of the shared arena, no per-root traversal."""
        assignment = {} if assignment is None else assignment
        if any(type(v) is not bool for v in assignment.values()):
            raise ValueError("Evidence assignments must be Boolean")
        values = []
        for kind, args in self._nodes:
            if kind == "token":
                value = assignment.get(args, True)
            elif kind in ("true", "false"):
                value = kind == "true"
            else:
                value = (any if kind == "or" else all)(values[c] for c in args)
            values.append(value)
        return values

    def tokens(self, root):
        return frozenset(
            self._nodes[i][1] for i in self._reachable(root) if self._nodes[i][0] == "token"
        )

    def substitute(self, root, replacements):
        """Simultaneous symbolic substitution; replacement expressions are not re-substituted."""
        for value in replacements.values():
            if type(value) is not bool:
                self._check(value)
        mapped = {}
        for index in self._reachable(root):
            kind, args = self._nodes[index]
            if kind == "token" and args in replacements:
                value = replacements[args]
                mapped[index] = (
                    (self.true if value else self.false) if type(value) is bool else value
                )
            elif kind in ("or", "and"):
                mapped[index] = self._combine(kind, [mapped[child] for child in args])
            else:
                mapped[index] = Expr(self, index)
        return mapped[root.index]

    def trace(self, root):
        return tuple(
            {"id": i, "operation": self._nodes[i][0], "arguments": self._nodes[i][1]}
            for i in self._reachable(root)
        )

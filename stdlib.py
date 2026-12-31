"""
Quill's standard library: every built-in function, in one place.

Each built-in is a plain Python function `fn(interp, args, tok)`:
    interp  the running interpreter (for output/input hooks and callbacks)
    args    the evaluated Quill arguments, as a Python list
    tok     the call's '(' token, so errors point at the call site

`@builtin(name, arity)` registers it. arity=None means the function checks
its own argument count (optional or variable arguments).

Both engines (tree-walker and closure compiler) share this file. The only
engine-specific part is calling *back* into Quill code (map, filter, sort's
key, ...), which goes through call_function() below. It works because both
engines' function objects implement the same .call(interp, args, tok).

Design rules, matching the rest of Quill:
  * Strict types: no silent conversion. join() wants strings and says how to
    get them; sort/min/max won't compare a number with a string.
  * Nothing mutates its input except the obviously-mutating push/pop/remove.
    sort, reverse and slice return new values.
  * Whole-number results are ints: sqrt(9) is 3, like 6 / 2 is 3.
"""

import math
import time
from decimal import ROUND_HALF_UP, Decimal

from interpreter import (Builtin, CyclicKeyError, QuillFunction, QuillRuntimeError, arity_error,
                         is_number, is_truthy, key_value, map_key, quill_equal, stringify,
                         type_name)

BUILTINS = []          # (name, arity, fn), installed by Interpreter.__init__


def builtin(name, arity=None):
    def register(fn):
        BUILTINS.append((name, arity, fn))
        return fn
    return register


# ------------------------------------------------------------------ helpers

ORDINALS = ["1st", "2nd", "3rd"]


def ordinal(i):
    return ORDINALS[i] if i < 3 else f"{i + 1}th"


def need(fname, v, ok, what, tok, position=None):
    """Raise a uniform error unless ok(v): 'f() needs a string, got number'."""
    if not ok(v):
        where = f" as its {ordinal(position)} argument" if position is not None else ""
        raise QuillRuntimeError(f"{fname}() needs {what}{where}, got {type_name(v)}", tok)
    return v


def is_str(v):
    return type(v) is str


def is_list(v):
    return type(v) is list


def is_int(v):
    return type(v) is int           # excludes bool (a subclass of int)


def is_seq(v):
    return type(v) in (str, list)


def count_args(fname, args, low, high, tok):
    if not low <= len(args) <= high:
        expected = str(low) if low == high else f"{low} or {high}" if high == low + 1 \
            else f"{low} to {high}"
        raise QuillRuntimeError(
            f"{fname}() takes {expected} arguments but got {len(args)}", tok)


def whole(x):
    """3.0 -> 3, so results look like Quill's other arithmetic (6 / 2 is 3)."""
    if type(x) is float and x.is_integer():
        return int(x)
    return x


def call_function(interp, fname, fn, args, tok, position):
    """Call a Quill function (or built-in) from inside a built-in.

    This is the one bridge from Python back into Quill. It works on both
    engines because QuillFunction (tree-walker) and CompiledFunction (closure
    compiler) share the .call(interp, args, tok) interface. A `return` inside
    the callback ends the callback, not the built-in."""
    need(fname, fn, lambda f: isinstance(f, (QuillFunction, Builtin)),
         "a function", tok, position)
    if fn.arity is not None and len(args) != fn.arity:
        raise arity_error(fn, len(args), tok)
    return fn.call(interp, args, tok)


def check_orderable(fname, values, tok):
    """sort/min/max order numbers OR strings, never a mix (strict types)."""
    kind = None
    for v in values:
        k = "number" if is_number(v) else "string" if is_str(v) else None
        if k is None:
            raise QuillRuntimeError(
                f"{fname}() can only order numbers or strings, got {type_name(v)}", tok)
        if kind is None:
            kind = k
        elif k != kind:
            raise QuillRuntimeError(f"{fname}() can't compare {kind} and {k}", tok)


# ---------------------------------------------------------------- core / IO

@builtin("print")
def _print(interp, args, tok):
    interp.output(" ".join(stringify(a) for a in args))


@builtin("input")
def _input(interp, args, tok):
    if len(args) > 1:
        raise QuillRuntimeError("input() takes at most 1 argument", tok)
    return interp.input_fn(stringify(args[0]) if args else "")


@builtin("type", 1)
def _type(interp, args, tok):
    return type_name(args[0])


@builtin("clock", 0)
def _clock(interp, args, tok):
    return time.time()


@builtin("str", 1)
def _str(interp, args, tok):
    return stringify(args[0])


@builtin("num", 1)
def _num(interp, args, tok):
    v = args[0]
    if is_number(v):
        return v
    if isinstance(v, str):
        try:
            return int(v)
        except ValueError:
            try:
                return float(v)
            except ValueError:
                pass
    raise QuillRuntimeError(f"Can't convert {stringify(v, nested=True)} to a number", tok)


@builtin("len", 1)
def _len(interp, args, tok):
    if not isinstance(args[0], (str, list, dict)):
        raise QuillRuntimeError(
            f"len() needs a string, list, or map, got {type_name(args[0])}", tok)
    return len(args[0])


@builtin("range")
def _range(interp, args, tok):
    if not 1 <= len(args) <= 3:
        raise QuillRuntimeError("range() takes 1 to 3 arguments", tok)
    if not all(type(a) is int for a in args):
        raise QuillRuntimeError("range() needs whole numbers", tok)
    if len(args) == 3 and args[2] == 0:
        raise QuillRuntimeError("range() step can't be zero", tok)
    return list(range(*args))


# ------------------------------------------------------------------ strings

@builtin("split")
def _split(interp, args, tok):
    # split(s)       -> words, splitting on runs of whitespace
    # split(s, sep)  -> pieces around each exact `sep` (keeps empties)
    # split(s, "")   -> individual characters
    if not 1 <= len(args) <= 2:
        raise QuillRuntimeError(f"split() takes 1 or 2 arguments but got {len(args)}", tok)
    s = args[0]
    if not isinstance(s, str):
        raise QuillRuntimeError(f"split() needs a string, got {type_name(s)}", tok)
    if len(args) == 1:
        return s.split()
    sep = args[1]
    if not isinstance(sep, str):
        raise QuillRuntimeError(f"split() separator must be a string, got {type_name(sep)}", tok)
    if sep == "":
        return list(s)
    return s.split(sep)


@builtin("join")
def _join(interp, args, tok):
    """join(xs) or join(xs, sep): the reverse of split."""
    count_args("join", args, 1, 2, tok)
    xs = need("join", args[0], is_list, "a list", tok, 0)
    sep = need("join", args[1], is_str, "a string", tok, 1) if len(args) == 2 else ""
    for i, x in enumerate(xs):
        if not is_str(x):
            raise QuillRuntimeError(
                f"join() needs a list of strings, but item {i} is a {type_name(x)}. "
                f"Use map(xs, str) to convert", tok)
    return sep.join(xs)


@builtin("upper", 1)
def _upper(interp, args, tok):
    return need("upper", args[0], is_str, "a string", tok).upper()


@builtin("lower", 1)
def _lower(interp, args, tok):
    return need("lower", args[0], is_str, "a string", tok).lower()


@builtin("trim", 1)
def _trim(interp, args, tok):
    return need("trim", args[0], is_str, "a string", tok).strip()


@builtin("replace", 3)
def _replace(interp, args, tok):
    s, old, new = (need("replace", a, is_str, "a string", tok, i) for i, a in enumerate(args))
    if old == "":
        raise QuillRuntimeError("replace() can't search for an empty string", tok)
    return s.replace(old, new)


@builtin("starts_with", 2)
def _starts_with(interp, args, tok):
    s, prefix = (need("starts_with", a, is_str, "a string", tok, i) for i, a in enumerate(args))
    return s.startswith(prefix)


@builtin("ends_with", 2)
def _ends_with(interp, args, tok):
    s, suffix = (need("ends_with", a, is_str, "a string", tok, i) for i, a in enumerate(args))
    return s.endswith(suffix)


# ---------------------------------------------------- search and sequences

def _find(fname, haystack, needle, tok):
    """Index of needle in a string (substring) or list (Quill equality), or -1."""
    need(fname, haystack, is_seq, "a string or list", tok, 0)
    if is_str(haystack):
        if not is_str(needle):
            raise QuillRuntimeError(
                f"{fname}() can only search a string for a string, got {type_name(needle)}", tok)
        return haystack.find(needle)
    for i, x in enumerate(haystack):
        if quill_equal(x, needle):      # so contains([1], true) is false, like ==
            return i
    return -1


@builtin("contains", 2)
def _contains(interp, args, tok):
    return _find("contains", args[0], args[1], tok) != -1


@builtin("index_of", 2)
def _index_of(interp, args, tok):
    return _find("index_of", args[0], args[1], tok)


@builtin("slice")
def _slice(interp, args, tok):
    """slice(x, start) or slice(x, start, end): end excluded, negatives count
    from the end, out-of-range bounds are clamped (like Python slicing)."""
    count_args("slice", args, 2, 3, tok)
    x = need("slice", args[0], is_seq, "a string or list", tok, 0)
    for i in range(1, len(args)):
        need("slice", args[i], is_int, "a whole number", tok, i)
    end = args[2] if len(args) == 3 else None
    return x[args[1]:end]


@builtin("reverse", 1)
def _reverse(interp, args, tok):
    return need("reverse", args[0], is_seq, "a string or list", tok)[::-1]


# ------------------------------------------------- lists and higher-order

@builtin("push", 2)
def _push(interp, args, tok):
    if not isinstance(args[0], list):
        raise QuillRuntimeError(f"push() needs a list, got {type_name(args[0])}", tok)
    args[0].append(args[1])


@builtin("pop", 1)
def _pop(interp, args, tok):
    if not isinstance(args[0], list):
        raise QuillRuntimeError(f"pop() needs a list, got {type_name(args[0])}", tok)
    if not args[0]:
        raise QuillRuntimeError("pop() from an empty list", tok)
    return args[0].pop()


@builtin("map", 2)
def _map(interp, args, tok):
    xs, f = need("map", args[0], is_list, "a list", tok, 0), args[1]
    return [call_function(interp, "map", f, [x], tok, 1) for x in list(xs)]


@builtin("filter", 2)
def _filter(interp, args, tok):
    xs, keep = need("filter", args[0], is_list, "a list", tok, 0), args[1]
    # Quill truthiness: only false and nil drop an item.
    return [x for x in list(xs) if is_truthy(call_function(interp, "filter", keep, [x], tok, 1))]


@builtin("reduce", 3)
def _reduce(interp, args, tok):
    """reduce(xs, fn(acc, x) {...}, start)"""
    xs, f, acc = need("reduce", args[0], is_list, "a list", tok, 0), args[1], args[2]
    for x in list(xs):
        acc = call_function(interp, "reduce", f, [acc, x], tok, 1)
    return acc


@builtin("sort")
def _sort(interp, args, tok):
    """sort(xs) or sort(xs, key): a NEW sorted list. With a key function the
    list is ordered by key(x), e.g. sort(words, len). Stable: equal items
    keep their original order."""
    count_args("sort", args, 1, 2, tok)
    xs = list(need("sort", args[0], is_list, "a list", tok, 0))
    if len(args) == 1:
        check_orderable("sort", xs, tok)
        return sorted(xs)
    keys = [call_function(interp, "sort", args[1], [x], tok, 1) for x in xs]
    check_orderable("sort", keys, tok)
    order = sorted(range(len(xs)), key=keys.__getitem__)
    return [xs[i] for i in order]


# --------------------------------------------------------------------- maps

def need_map(name, v, tok):
    if not isinstance(v, dict):
        raise QuillRuntimeError(f"{name}() needs a map, got {type_name(v)}", tok)


@builtin("keys", 1)
def _keys(interp, args, tok):
    need_map("keys", args[0], tok)
    return [key_value(k) for k in args[0]]


@builtin("values", 1)
def _values(interp, args, tok):
    need_map("values", args[0], tok)
    return list(args[0].values())


@builtin("has", 2)
def _has(interp, args, tok):
    need_map("has", args[0], tok)
    try:
        return map_key(args[1]) in args[0]
    except CyclicKeyError:      # can't be a key, so it isn't one
        return False


@builtin("remove", 2)
def _remove(interp, args, tok):
    need_map("remove", args[0], tok)
    key = interp._checked_key(args[1], tok)
    if key not in args[0]:
        raise QuillRuntimeError(f"Key {stringify(args[1], nested=True)} not found in map", tok)
    return args[0].pop(key)


# ------------------------------------------------------------------ numbers

def need_num(fname, v, tok, position=None):
    return need(fname, v, is_number, "a number", tok, position)


def _extreme(fname, args, tok, pick):
    """min/max: either one list argument, or two or more values."""
    if not args:
        raise QuillRuntimeError(f"{fname}() needs a list or at least 2 values", tok)
    if len(args) == 1:
        values = need(fname, args[0], is_list, "a list (or 2+ values)", tok)
        if not values:
            raise QuillRuntimeError(f"{fname}() of an empty list", tok)
    else:
        values = args
    check_orderable(fname, values, tok)
    return pick(values)


@builtin("min")
def _min(interp, args, tok):
    return _extreme("min", args, tok, min)


@builtin("max")
def _max(interp, args, tok):
    return _extreme("max", args, tok, max)


@builtin("sum", 1)
def _sum(interp, args, tok):
    xs = need("sum", args[0], is_list, "a list", tok)
    for i, x in enumerate(xs):
        if not is_number(x):
            raise QuillRuntimeError(
                f"sum() needs a list of numbers, but item {i} is a {type_name(x)}", tok)
    return sum(xs)


@builtin("abs", 1)
def _abs(interp, args, tok):
    return abs(need_num("abs", args[0], tok))


def _need_finite(fname, x, tok):
    if not math.isfinite(x):
        raise QuillRuntimeError(f"{fname}() needs a finite number, got {x}", tok)


@builtin("floor", 1)
def _floor(interp, args, tok):
    x = need_num("floor", args[0], tok)
    _need_finite("floor", x, tok)
    return math.floor(x)


@builtin("ceil", 1)
def _ceil(interp, args, tok):
    x = need_num("ceil", args[0], tok)
    _need_finite("ceil", x, tok)
    return math.ceil(x)


@builtin("round")
def _round(interp, args, tok):
    """round(x) or round(x, digits). Halves round AWAY from zero (2.5 -> 3,
    -2.5 -> -3), the rule people learn in school, unlike Python's
    round-half-to-even (round(2.5) == 2). Decimal(str(x)) rounds the number
    as written, so round(2.675, 2) is 2.68, not 2.67."""
    count_args("round", args, 1, 2, tok)
    x = need_num("round", args[0], tok, 0)
    _need_finite("round", x, tok)
    digits = need("round", args[1], is_int, "a whole number", tok, 1) if len(args) == 2 else 0
    if digits < 0:
        raise QuillRuntimeError(f"round() digits can't be negative, got {digits}", tok)
    rounded = Decimal(str(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return int(rounded) if digits == 0 else whole(float(rounded))


@builtin("sqrt", 1)
def _sqrt(interp, args, tok):
    x = need_num("sqrt", args[0], tok)
    if x < 0:
        raise QuillRuntimeError(f"sqrt() of a negative number ({x})", tok)
    return whole(math.sqrt(x))

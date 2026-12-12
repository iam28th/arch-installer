# reimplementation of a small subset of pydantic functionality

from collections.abc import Callable
from functools import wraps
from inspect import signature
from typing import Annotated, ParamSpec, TypeVar

PositiveInt = Annotated[int, "positive"]
NonNegativeInt = Annotated[int, "nonnegative"]

P = ParamSpec("P")
R = TypeVar("R")


def validate_call(func: Callable[P, R]) -> Callable[P, R]:
    """check positive and nonnegative integers and booleans before calling func

    other annotations are left to static type checkers
    """
    sig = signature(func)

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
        for name, value in bound.arguments.items():
            annotation = sig.parameters[name].annotation
            # bool is a subclass of int but cannot represent a partition size
            if annotation == PositiveInt and (type(value) is not int or value <= 0):
                raise ValueError(f"{name} must be a positive integer")
            if annotation == NonNegativeInt and (type(value) is not int or value < 0):
                raise ValueError(f"{name} must be a nonnegative integer")
            if annotation is bool and type(value) is not bool:
                raise ValueError(f"{name} must be a boolean")
        return func(*args, **kwargs)

    return wrapper

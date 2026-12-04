"""Pydantic domain models for Tabelog data (restaurants, reviews, ...)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type FetchedVia = Literal["direct", "solver"]


class Page(BaseModel):
    """A fetched tabelog.com page, the input of every parser."""

    model_config = ConfigDict(frozen=True)

    path: str
    """The requested path, e.g. `/tokyo/A1301/A130101/13002251/`."""

    url: str
    """The final URL after redirects."""

    html: str
    fetched_via: FetchedVia
    """`direct` from tabelog.com, or `solver` through FlareSolverr."""

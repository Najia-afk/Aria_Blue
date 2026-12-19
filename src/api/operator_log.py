"""The operator's action log (C-9): one row per action of the operator that has no ticket.

Two FastAPI dependencies write it once a route has done its work: ``log_admin_action`` on the
routers behind the admin key, and ``log_operator_action`` on the other routers, where it records
a request made with the dashboard's operator key and one whose caller a route took for the
operator (``auth.is_operator_request``: every caller, when no admin key is configured outside
production). The row holds the class of the key the request really came with. A read is not an
action. A route that raises records nothing.

The action is the method and the path of the route, and the target is its path parameters,
unless the route names them (``name_action``): a review is recorded as the decision it made.

Append-only: ``record`` inserts and nothing here or elsewhere updates or deletes a row. A row
that cannot be written is a warning in the log and never fails the operator's request.
"""
import logging

from starlette.requests import HTTPConnection

from auth import OPERATOR, key_class, was_taken_for_the_operator

logger = logging.getLogger("aria.api.operator_log")

_READS = frozenset({"GET", "HEAD", "OPTIONS"})


def name_action(request, action: str, target: str | None = None) -> None:
    """Called by a route: the name of what it did and on what, for the row of this request."""
    state = getattr(request, "state", None)
    if state is not None:
        state.operator_action, state.operator_target = action, target


def _described(request: HTTPConnection) -> tuple[str, str | None]:
    """(action, target) of a request: what its route named, else its method, route path and path parameters."""
    path = getattr(request.scope.get("route"), "path", None) or request.url.path
    action = getattr(request.state, "operator_action", None) or f"{request.scope.get('method')} {path}"
    parameters = " ".join(f"{name}={value}" for name, value in request.path_params.items())
    return action, getattr(request.state, "operator_target", None) or parameters or None


async def record(request: HTTPConnection, made_with: str) -> None:
    """Append the row of the action that ``request`` carried out. Never raises."""
    try:
        from db.models import OperatorAction
        from db.session import AsyncSessionLocal

        action, target = _described(request)
        columns = OperatorAction.__table__.c
        async with AsyncSessionLocal() as db:
            db.add(OperatorAction(
                key_class=made_with, action=action[:columns.action.type.length],
                target=target[:columns.target.type.length] if target else None,
            ))
            await db.commit()
    except Exception as exc:
        # The class of the error only: the text of a database error can quote a stored value.
        logger.warning("Operator action not recorded (%s): %s", request.url.path, type(exc).__name__)


def _is_action(request: HTTPConnection) -> bool:
    return request.scope.get("type") == "http" and request.scope.get("method") not in _READS


async def log_admin_action(request: HTTPConnection):
    """Dependency of the routers behind the admin key: records what the route did, after it did it."""
    yield
    if _is_action(request):
        await record(request, key_class(request))


async def log_operator_action(request: HTTPConnection):
    """Dependency of the other routers: records what was done with the operator key, or as the operator."""
    yield
    made_with = key_class(request)
    if _is_action(request) and (made_with == OPERATOR or was_taken_for_the_operator(request)):
        await record(request, made_with)

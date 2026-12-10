import os
from typing import Annotated

import typer
from pydoover.api.auth import ConfigManager
from typer import Option

from doover_cli.api import ControlClientUnavailableError, DooverCLISession


def _trusted_publisher_provider() -> str | None:
    """The CI provider to use for the trusted-publisher (OIDC) flow, or None.

    Triggers on explicit opt-in (`DOOVER_TRUSTED_PUBLISHER`, value is the provider
    or a truthy flag meaning GitHub), or automatically inside a GitHub Actions job
    that has `permissions: id-token: write` — so `doover app publish` just works."""
    explicit = os.environ.get("DOOVER_TRUSTED_PUBLISHER")
    if explicit:
        return "GH" if explicit.lower() in ("1", "true", "yes", "github") else explicit
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get(
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN"
    ):
        return "GH"
    return None


def ci_session(provider: str | None) -> DooverCLISession | None:
    """A session for a CI job with no stored secret, or None: a named service
    account, else on GitHub (no publisher named) the account whose trusted
    identity matches this job, falling back to trusted publishing.

    An API key's trusted identity and a trusted publisher expect different
    audiences (`doover` and `https://api.doover.com`), so each has its own
    setting: the shared app workflow sets DOOVER_OIDC_AUDIENCE for publishing."""
    account_audience = os.environ.get("DOOVER_SERVICE_ACCOUNT_AUDIENCE")
    publisher_audience = os.environ.get("DOOVER_OIDC_AUDIENCE")
    data_url = os.environ.get("DOOVER_DATA_API_BASE_URL")
    control_url = os.environ.get("DOOVER_CONTROL_API_BASE_URL")

    service_account = os.environ.get("DOOVER_SERVICE_ACCOUNT")
    if service_account:
        return DooverCLISession.from_service_account(
            service_account,
            audience=account_audience,
            data_base_url=data_url,
            control_base_url=control_url,
        )
    if provider == "GH" and not os.environ.get("DOOVER_TRUSTED_PUBLISHER"):
        return DooverCLISession.from_github_actions(
            account_audience=account_audience,
            publisher_audience=publisher_audience,
            data_base_url=data_url,
            control_base_url=control_url,
        )
    if provider:
        return DooverCLISession.from_trusted_publisher(
            provider=provider,
            audience=publisher_audience,
            control_base_url=control_url,
        )
    return None


def setup_session(
    profile_name: str,
    config_manager: ConfigManager | None = None,
) -> DooverCLISession:
    if os.environ.get("DOOVER_API_TOKEN"):
        return DooverCLISession.from_env()

    session = ci_session(_trusted_publisher_provider())
    if session:
        return session

    manager = config_manager or ConfigManager(profile_name)
    manager.current_profile = profile_name
    return DooverCLISession.from_profile(profile_name, config_manager=manager)


def profile_callback(value: str | None):
    from .state import state

    profile_name = value or "default"
    state.profile_name = profile_name
    state._session = None
    if state.config_manager is not None:
        state.config_manager.current_profile = profile_name
    return profile_name


def agent_callback(value: str | None):
    from .state import state

    if value is None:
        state.agent_id = None
        return value

    try:
        state.agent_id = int(value)
    except ValueError as exc:
        raise typer.BadParameter(
            "Please provide --agent with an integer Doover agent ID.",
            param_hint="--agent",
        ) from exc
    return value


ProfileAnnotation = Annotated[
    str | None,
    Option(
        "--profile",
        help="Config profile to use for this request.",
        callback=profile_callback,
    ),
]
AgentAnnotation = Annotated[
    str | None,
    Option(
        "--agent",
        help="Doover agent ID to use for this request.",
        callback=agent_callback,
    ),
]


def exit_for_unsupported_control_command(command_name: str) -> None:
    try:
        raise ControlClientUnavailableError(command_name)
    except ControlClientUnavailableError as exc:
        from .sentry import capture_handled_exception

        print(exc)
        capture_handled_exception(
            exc,
            command=command_name,
            message=str(exc),
        )
        raise typer.Exit(1) from exc

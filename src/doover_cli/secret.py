from typing import Annotated

import typer
from typer import Argument, Option

from .utils.api import AgentAnnotation, ProfileAnnotation
from .utils.state import state

app = typer.Typer(no_args_is_help=True)

NameArgument = Annotated[str, Argument(help="Secret name: letters, digits, _ and -.")]


def _client():
    session = state.session
    return (
        session.get_data_client(),
        session.require_agent_id(state.agent_id),
        state.renderer,
    )


def _value(value: str | None) -> str:
    # Prompting keeps the value out of shell history.
    if value is not None:
        return value
    return typer.prompt("Value", hide_input=True, confirmation_prompt=True)


@app.command(name="list")
def list_secrets(
    inherited: Annotated[
        bool, Option(help="Also the secrets of the groups above the agent.")
    ] = False,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """List an agent's secrets (names and details, never values)."""
    client, agent_id, renderer = _client()
    with renderer.loading("Loading secrets..."):
        secrets = client.list_secrets(agent_id, inherited=inherited)
    renderer.render_list(secrets)


@app.command()
def get(
    name: NameArgument,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Show a secret's details, not its value."""
    client, agent_id, renderer = _client()
    renderer.render(client.get_secret_metadata(agent_id, name))


@app.command()
def create(
    name: NameArgument,
    value: Annotated[
        str | None, Option(help="The value. Prompted for (hidden) if left out.")
    ] = None,
    description: Annotated[str | None, Option(help="What the secret is for.")] = None,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Create a secret on an agent (a device or a group)."""
    client, agent_id, renderer = _client()
    renderer.render(client.create_secret(agent_id, name, _value(value), description))


@app.command(name="set")
def set_value(
    name: NameArgument,
    value: Annotated[
        str | None, Option(help="The new value. Prompted for (hidden) if left out.")
    ] = None,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Replace a secret's value."""
    client, agent_id, renderer = _client()
    renderer.render(client.set_secret_value(agent_id, name, _value(value)))


@app.command()
def describe(
    name: NameArgument,
    description: Annotated[str, Argument(help="The new description.")],
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Change a secret's description."""
    client, agent_id, renderer = _client()
    renderer.render(client.update_secret(agent_id, name, description))


@app.command()
def delete(
    name: NameArgument,
    yes: Annotated[bool, Option("--yes", "-y", help="Don't ask to confirm.")] = False,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Delete a secret. Apps that reference it can no longer read it."""
    client, agent_id, _ = _client()
    if not yes:
        typer.confirm(f"Delete secret {name}?", abort=True)
    client.delete_secret(agent_id, name)
    print(f"Deleted {name}.")


@app.command()
def reveal(
    name: NameArgument,
    _profile: ProfileAnnotation = None,
    _agent: AgentAnnotation = None,
):
    """Print a secret's value. Every read is recorded in the agent's audit log."""
    client, agent_id, _ = _client()
    print(client.get_secret(agent_id, name)["value"])

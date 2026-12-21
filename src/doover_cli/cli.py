from doover_cli.renderer import Renderer
from typing import Annotated, Optional

import click
import typer

from pydoover.api.auth import ConfigManager

from .apps.apps import app as apps_app
from .apps.app_install import app as app_install_app
from .config_schema import app as config_schema_app
from .notification_schema import app as notification_schema_app
from .ui_schema import app as ui_schema_app
from .simulator import app as simulators_app
from .agent import app as agents_app
from .channel import app as channels_app
from .doover_config import app as doover_config_app
from .dda_logs import app as dda_logs_app
from .apps.device import app as device_app
from .apps.device_type import app as device_type_app
from .grpc import app as grpc_app
from .login import app as login_app
from .report import app as reports_app
from .secret import app as secrets_app
from .apps import tunnel as tunnel_cmd
from .user import org_app, users_app
from .utils import sentry as sentry_utils
from .utils.state import state

app = typer.Typer(no_args_is_help=True)
app.add_typer(
    apps_app, name="app", help="Manage applications and their configurations."
)
app.add_typer(
    app_install_app,
    name="app-install",
    help="Manage application installations in Doover 2.0.",
)
app.add_typer(
    config_schema_app, name="config-schema", help="Manage application config schemas."
)
app.add_typer(ui_schema_app, name="ui-schema", help="Manage application UI schemas.")
app.add_typer(
    notification_schema_app,
    name="notification-schema",
    help="Manage application notification schemas.",
)
app.add_typer(
    simulators_app, name="simulator", help="Manage simulators and their configurations."
)
app.add_typer(agents_app, name="agent", help="Manage agents and their configurations.")
app.add_typer(
    channels_app, name="channel", help="Manage channels and their configurations."
)
app.add_typer(
    doover_config_app, name="doover-config", help="Manage doover configuration files."
)
app.add_typer(login_app)
app.add_typer(reports_app, name="report", help="Generate and manage reports.")
app.add_typer(secrets_app, name="secret", help="Manage secrets on devices and groups.")
app.command(
    name="tunnel",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)(tunnel_cmd.connect)
app.command(
    name="ssh",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)(tunnel_cmd.ssh)
app.add_typer(grpc_app, name="grpc", help="Interact with running gRPC servers.")
app.add_typer(dda_logs_app, name="dda-logs", help="Convert DDA message logs to JSON.")
app.add_typer(device_app, name="device", help="Manipulate devices in Doover 2.0")
app.add_typer(
    device_type_app, name="device-type", help="Manipulate device types in Doover 2.0"
)
app.add_typer(org_app, name="org", help="Manage the current organisation.")
app.add_typer(users_app, name="users", help="Manage users.")


def version_callback(value: bool):
    if value:
        from importlib import metadata

        version = metadata.version("doover-cli")
        print(f"Doover CLI: {version}")
        raise typer.Exit()


@app.callback()
def load_ctx(
    debug: Annotated[
        bool, typer.Option(help="Enable debug output, including error messages")
    ] = False,
    json: Annotated[
        bool, typer.Option(help="Set flag to output results in json format")
    ] = False,
    render: Annotated[
        Renderer, typer.Option(help="Set flag to output results in json format")
    ] = Renderer.default,
    version: Annotated[
        Optional[bool], typer.Option("--version", callback=version_callback)
    ] = None,
):
    state.agent_id = None
    state.profile_name = "default"
    state.config_manager = ConfigManager("default")
    state._session = None
    state.debug = debug

    if render is not None and json:
        raise typer.BadParameter("Cannot use --json and --renderer together.")

    state.renderer_name = render

    # return ctx.invoke(ctx.obj, *args, **kwargs)


def main():
    """
    Main entry point for the Doover CLI.
    """
    sentry_utils.init_sentry()

    try:
        app()
    except click.exceptions.Exit:
        raise
    except click.Abort:
        raise
    except Exception as exc:
        sentry_utils._capture_exception(
            exc,
            handled=False,
            command=sentry_utils.current_command_path(),
        )
        raise
    finally:
        sentry_utils.flush_sentry()

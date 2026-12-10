import os

import typer

from pydoover.api import DataClient, ControlClient
from pydoover.api.auth._base import SyncAuthBase
from pydoover.models.data.exceptions import TokenRefreshError
from pydoover.api.auth import ConfigManager

from .auth import DooverCLIAuthClient


class DooverCLISession:
    def __init__(
        self,
        *,
        config_manager: ConfigManager | None,
        profile_name: str | None,
        auth: DooverCLIAuthClient,
        control_client=None,
    ):
        self.config_manager = config_manager
        self.profile_name = profile_name
        self.auth = auth
        self.control_client = control_client
        self._data_client: DataClient | None = None
        self._control_client: ControlClient | None = None

    @classmethod
    def from_profile(
        cls,
        profile_name: str,
        *,
        config_manager: ConfigManager | None = None,
        timeout: float = 60.0,
    ) -> "DooverCLISession":
        manager = config_manager or ConfigManager(profile_name)
        manager.current_profile = profile_name
        auth = DooverCLIAuthClient.from_profile_name(
            profile_name,
            config_manager=manager,
            timeout=timeout,
        )
        return cls(
            config_manager=manager,
            profile_name=profile_name,
            auth=auth,
        )

    @classmethod
    def from_trusted_publisher(
        cls,
        *,
        provider: str = "GH",
        oidc_token: str | None = None,
        audience: str | None = None,
        control_base_url: str | None = None,
        timeout: float = 60.0,
    ) -> "DooverCLISession":
        """Build a session that publishes via the trusted-publisher OIDC flow —
        no stored Doover secret. Inside GitHub Actions (provider 'GH' with
        id-token permission) the OIDC token is fetched automatically."""
        from pydoover.api.auth import TrustedPublisherAuthClient

        # audience defaults to pydoover's DEFAULT_DOOVER_OIDC_AUDIENCE when unset.
        kwargs = dict(
            provider=provider,
            oidc_token=oidc_token,
            control_base_url=control_base_url,
            timeout=timeout,
        )
        if audience:
            kwargs["audience"] = audience
        auth = TrustedPublisherAuthClient(**kwargs)
        return cls(config_manager=None, profile_name=None, auth=auth)

    @classmethod
    def from_service_account(
        cls,
        service_account_id: str,
        *,
        audience: str | None = None,
        data_base_url: str | None = None,
        control_base_url: str | None = None,
        timeout: float = 60.0,
    ) -> "DooverCLISession":
        """Build a session acting as a service account that trusts this CI job:
        the job's OIDC token (GitHub Actions, with id-token permission) is
        exchanged on doover-data for the account's token. No stored secret."""
        from pydoover.api.auth import ServiceAccountAuthClient

        kwargs = dict(timeout=timeout)
        if audience:
            kwargs["audience"] = audience
        if data_base_url:
            kwargs["data_base_url"] = data_base_url
        if control_base_url:
            kwargs["control_base_url"] = control_base_url
        auth = ServiceAccountAuthClient(service_account_id, **kwargs)
        return cls(config_manager=None, profile_name=None, auth=auth)

    @classmethod
    def from_github_actions(
        cls,
        *,
        account_audience: str | None = None,
        publisher_audience: str | None = None,
        data_base_url: str | None = None,
        control_base_url: str | None = None,
        timeout: float = 60.0,
    ) -> "DooverCLISession":
        """Inside GitHub Actions with no account named: the service account
        that trusts this job if data finds one, else trusted publishing."""
        from pydoover.api.auth import (
            ServiceAccountAuthClient,
            TrustedPublisherAuthClient,
        )

        account = dict(timeout=timeout)
        if data_base_url:
            account["data_base_url"] = data_base_url
        if control_base_url:
            account["control_base_url"] = control_base_url
        publisher = dict(
            provider="GH", control_base_url=control_base_url, timeout=timeout
        )
        if account_audience:
            account["audience"] = account_audience
        if publisher_audience:
            publisher["audience"] = publisher_audience
        auth = _ServiceAccountOrPublisher(
            ServiceAccountAuthClient(**account),
            TrustedPublisherAuthClient(**publisher),
            timeout=timeout,
        )
        return cls(config_manager=None, profile_name=None, auth=auth)

    @classmethod
    def from_env(cls, *, timeout: float = 60.0) -> "DooverCLISession":
        token = os.environ.get("DOOVER_API_TOKEN")
        if not token:
            raise RuntimeError("DOOVER_API_TOKEN is not set.")

        data_base_url = os.environ.get("DOOVER_DATA_API_BASE_URL")
        if not data_base_url:
            raise RuntimeError(
                "DOOVER_DATA_API_BASE_URL is required when DOOVER_API_TOKEN is set."
            )

        auth = DooverCLIAuthClient(
            token=token,
            data_base_url=data_base_url,
            timeout=timeout,
        )
        return cls(
            config_manager=None,
            profile_name=None,
            auth=auth,
        )

    def get_data_client(self) -> DataClient:
        if self._data_client is None:
            self._data_client = DataClient(auth=self.auth)
        return self._data_client

    def get_control_client(self) -> ControlClient:
        if self._control_client is None:
            self._control_client = ControlClient(auth=self.auth)
        return self._control_client

    def require_agent_id(self, agent_id: int | str | None) -> int:
        if agent_id is None:
            raise typer.BadParameter(
                "Please provide --agent with an integer Doover agent ID.",
                param_hint="--agent",
            )

        try:
            return int(agent_id)
        except (TypeError, ValueError) as exc:
            raise typer.BadParameter(
                "Please provide --agent with an integer Doover agent ID.",
                param_hint="--agent",
            ) from exc

    def resolve_agent_query(self, agent_query: str | None):
        if agent_query is None:
            return None
        raise NotImplementedError()
        # self.get_control_client().agents


class _ServiceAccountOrPublisher(SyncAuthBase):
    """The service account that trusts this CI job, found by data; if none
    does (data answers 401), trusted publishing, for the rest of the run."""

    def __init__(self, account, publisher, *, timeout: float):
        super().__init__(token=None, timeout=timeout)
        self._account = account
        self._publisher = publisher
        self._use_publisher = False
        self.control_base_url = getattr(account, "control_base_url", None) or getattr(
            publisher, "control_base_url", None
        )

    def refresh_access_token(self) -> None:
        if not self._use_publisher:
            try:
                self._account.refresh_access_token()
                self._set_access_token(
                    self._account.token, token_expires=self._account.token_expires
                )
                return
            except TokenRefreshError as e:
                if " 401 " not in f" {e} ":
                    raise
                self._use_publisher = True
        self._publisher.refresh_access_token()
        self._set_access_token(
            self._publisher.token, token_expires=self._publisher.token_expires
        )

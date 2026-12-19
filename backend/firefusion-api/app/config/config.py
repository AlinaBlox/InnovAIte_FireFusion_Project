from pydantic_settings import BaseSettings


# Reads service configuration from environment variables.
# Pydantic environment variable matching is case-insensitive.
class Environment(BaseSettings):
    db_url: str
    broker_url: str
    cache_url: str

    # Internal Backend service used to retrieve prepared DE records.
    aggregator_url: str = "http://aggregator-api:8080"

    # AI Modelling service address.
    #
    # host.docker.internal allows the Docker-based Backend to reach an
    # AI Modelling FastAPI process running directly on the developer's host.
    # This can later be replaced by a container/service URL without changing
    # the client implementation.
    ai_modelling_url: str = "http://host.docker.internal:8090"

    # Comma separated list of browser origins permitted to call this service.
    # Defaults to local development origins. Set CORS_ALLOWED_ORIGINS in any
    # deployed environment to the dashboard's real origin.
    cors_allowed_origins: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"

    @property
    def allowed_origins(self) -> list[str]:
        """Parse the configured origins into a list."""
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    # How long a served forecast is considered live before it is reported as
    # stale. Based on the confirmed 12-hour prediction cadence with an
    # additional 1-hour processing allowance (13 hours / 46800 seconds).
    forecast_stale_after_seconds: int = 46800

    # Shared psycopg AsyncConnectionPool sizing for the misinformation
    # database. db_pool_max_size times the number of running replicas of
    # this service must stay under PostgreSQL's max_connections.
    db_pool_min_size: int = 2
    db_pool_max_size: int = 10
    db_pool_timeout_seconds: float = 10.0

    # How long forecast_history rows are kept before prune_expired_history()
    # (run externally, see docs/forecast-history.md) deletes them.
    forecast_history_retention_days: int = 30

    # Distributed tracing. Off by default so local development is
    # unaffected unless explicitly enabled. See docs/distributed-tracing.md.
    otel_traces_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "tempo:4317"
    otel_service_name: str = "firefusion-api"


environment = Environment()  # type: ignore
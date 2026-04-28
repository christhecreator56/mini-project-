from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    use_redis: bool = True

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = ""
    mysql_enabled: bool = False

    # PostgreSQL (optional — live pg_stat_activity + EXPLAIN FORMAT JSON)
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = ""
    postgres_database: str = "postgres"
    postgres_enabled: bool = False
    postgres_sslmode: str = "prefer"

    risk_threshold: float = 0.72
    query_time_threshold_sec: float = 2.0
    telemetry_interval_sec: float = 1.0


settings = Settings()

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_username: str = "postgres"
    db_password: str = "postgres"
    db_database_name: str = "immich"
    db_hostname: str = "immich_postgres"
    db_port: int = 5432

    # Internal trigger server exposed by immich-analyze (--http-trigger-port),
    # reachable by container name on the shared "ansible" Docker network.
    trigger_url: str = "http://immich-analyze-backfill:8091"

    # Dedicated Immich API key (asset.read + asset.view only) used server-side
    # to proxy thumbnails — never exposed to the browser.
    immich_server_url: str = "http://immich_server:2283"
    immich_api_key: str = ""

    @property
    def database_dsn(self) -> str:
        return (
            f"postgresql://{self.db_username}:{self.db_password}"
            f"@{self.db_hostname}:{self.db_port}/{self.db_database_name}"
        )

    class Config:
        env_file = ".env"


settings = Settings()

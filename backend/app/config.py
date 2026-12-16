from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Later files win. "../.env" is the repo-root .env when you run from backend/.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://staydip:staydip@localhost:5432/staydip"

    # Needed only for the google_hotels source. Get one at https://serpapi.com
    serpapi_api_key: str | None = None

    # Metered sources (ones that cost quota) are not re-fetched for the same city and night
    # within this window unless you pass force=true.
    ingest_min_interval_minutes: int = 360


settings = Settings()

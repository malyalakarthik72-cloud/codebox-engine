from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    port: int = 8000
    redis_url: str = "redis://localhost:6379/0"
    exec_timeout_ms: int = 2000
    exec_startup_buffer_ms: int = 500
    exec_memory_limit: str = "128m"
    exec_cpu_limit: float = 0.5
    exec_pids_limit: int = 50
    exec_max_output_bytes: int = 65536


settings = Settings()

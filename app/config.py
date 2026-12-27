from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{BASE_DIR / 'twiggy.db'}"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: str = "gemini-3.1-flash-lite,gemini-3.8-flash,gemini-3.6-flash"

    simulator_step_seconds: int = 10
    confirmation_ttl_seconds: int = 300
    high_value_threshold_inr: int = 2000
    free_delivery_threshold_inr: int = 499
    standard_delivery_fee_inr: int = 35
    gst_rate: float = 0.05

    public_base_url: str = ""
    cors_origins: str = "*"
    data_dir: Path = BASE_DIR / "data"
    static_dir: Path = BASE_DIR / "app" / "static"

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Default city centers computed from the seeded dataset (restaurants.json)
CITY_DEFAULTS: dict[str, dict[str, object]] = {
    "Bengaluru": {
        "lat": 12.9680,
        "lng": 77.5871,
        "address": "42 Indiranagar 100ft Rd, Bengaluru 560038",
    },
    "Mumbai": {
        "lat": 19.0590,
        "lng": 72.8782,
        "address": "18 Linking Road, Bandra West, Mumbai 400050",
    },
    "Delhi": {
        "lat": 28.6225,
        "lng": 77.2146,
        "address": "14 Connaught Place Inner Circle, New Delhi 110001",
    },
    "Hyderabad": {
        "lat": 17.3892,
        "lng": 78.4804,
        "address": "25 Jubilee Hills Rd No 36, Hyderabad 500033",
    },
    "Chennai": {
        "lat": 13.0689,
        "lng": 80.2747,
        "address": "9 Khader Nawaz Khan Rd, Nungambakkam, Chennai 600006",
    },
    "Pune": {
        "lat": 18.5116,
        "lng": 73.8745,
        "address": "7 FC Road, Shivajinagar, Pune 411004",
    },
}

DEFAULT_CITY = "Bengaluru"


def get_city_defaults(city: str) -> dict[str, object]:
    for name, info in CITY_DEFAULTS.items():
        if name.lower() == (city or "").strip().lower():
            return {"city": name, **info}
    return {"city": DEFAULT_CITY, **CITY_DEFAULTS[DEFAULT_CITY]}

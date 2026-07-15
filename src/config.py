import os
from dotenv import load_dotenv

# Load local .env if present
load_dotenv()

class Settings:
    ENV: str = os.getenv("ENV", "development")
    
    # Database Settings
    # Use SQLite by default for easy local start and testing.
    # Note: For SQLite, if we use SQLAlchemy async, it needs aiosqlite, so we can support both.
    # Since we are using standard synchronous SQLAlchemy (which is extremely solid and runs everywhere),
    # the default URL is sqlite:///./approval_service.db
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./approval_service.db")
    
    # If the database URL starts with postgres:// we can replace it with postgresql:// for compatibility with SQLAlchemy
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

    # Server Settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

settings = Settings()

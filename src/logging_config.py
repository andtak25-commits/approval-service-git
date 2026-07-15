import logging
import re
from typing import Any

# Regex patterns for scrubbing sensitive data
EMAIL_REGEX = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
URL_QUERY_REGEX = re.compile(r"(https?://[^\s\"'<>?#]+)(\?[^\s\"'<>]*)?")
TOKEN_REGEX = re.compile(
    r"(?i)(bearer\s+|token\s*[:=]\s*|api[-_]?key\s*[:=]\s*|secret\s*[:=]\s*|password\s*[:=]\s*|key\s*[:=]\s*)[\"']?[a-zA-Z0-9\-_=+\/]{12,}[\"']?",
)

class PrivacyFilter(logging.Filter):
    """
    A logging filter that scrubs PII and secrets (emails, tokens, query params)
    from log messages before they are written.
    """
    def filter(self, record: logging.LogRecord) -> bool:
        if not isinstance(record.msg, str):
            record.msg = str(record.msg)
        
        record.msg = self.scrub_text(record.msg)
        
        if record.args:
            # If args are present, they might be formatted into the message later.
            # We scrub them if they are strings.
            new_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    new_args.append(self.scrub_text(arg))
                else:
                    new_args.append(arg)
            record.args = tuple(new_args)
            
        return True

    @classmethod
    def scrub_text(cls, text: str) -> str:
        if not text:
            return text
        
        # 1. Scrub Emails
        text = EMAIL_REGEX.sub("[EMAIL_REDACTED]", text)
        
        # 2. Scrub Bearer tokens and API keys
        text = TOKEN_REGEX.sub(r"\1[SECRET_REDACTED]", text)
        
        # 3. Scrub URL query parameters (which often contain signatures, expires, etc)
        def scrub_url(match: re.Match) -> str:
            base_url = match.group(1)
            query = match.group(2)
            if query:
                return f"{base_url}?[REDACTED_QUERY]"
            return base_url
            
        text = URL_QUERY_REGEX.sub(scrub_url, text)
        
        return text

def setup_logging() -> None:
    """Configures system-wide logging with the privacy filter."""
    logger = logging.getLogger("approval_service")
    logger.setLevel(logging.INFO)
    
    # Avoid duplicate handlers if setup is called multiple times
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(PrivacyFilter())
        logger.addHandler(handler)
        
    # Also apply the privacy filter to the root logger handlers to capture third-party logs
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        handler.addFilter(PrivacyFilter())

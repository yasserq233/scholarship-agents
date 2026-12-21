import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
SITE_DIR = Path(os.getenv("SITE_DIR", ROOT / "site"))

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
INTERVAL_HOURS = float(os.getenv("INTERVAL_HOURS", "12"))
MIN_CONFIDENCE = float(os.getenv("MIN_CONFIDENCE", "0.8"))
MAX_SEARCHES = int(os.getenv("MAX_SEARCHES", "8"))
# Show scholarships whose opening date is still in the future (with that date).
SHOW_UPCOMING = os.getenv("SHOW_UPCOMING", "true").lower() == "true"

# Each run searches one region; the focus rotates every interval so that
# coverage widens over a day without one giant search.
FOCUS = [
    "Europe (Germany, France, Sweden, Netherlands, Hungary, Italy, Spain)",
    "East and Southeast Asia (Japan, South Korea, China, Taiwan, Malaysia)",
    "Turkey, the Gulf states and the wider Middle East",
    "United Kingdom, Ireland and other Commonwealth countries",
    "United States, Canada, Australia and New Zealand",
    "Africa, Latin America and multi-country programmes",
]

# A URL counts as "official" if the host is on this list or looks like a
# government / academic domain. Anything else goes to the review queue.
OFFICIAL_ALLOWLIST = {
    "chevening.org", "daad.de", "fulbrightprogram.org", "gatescambridge.org",
    "si.se", "stipendiumhungaricum.hu", "erasmusmundus.eu",
}
OFFICIAL_SUFFIXES = (".gov", ".edu", ".int", ".europa.eu")

# ---- Details Agent
DETAILS_PER_RUN = int(os.getenv("DETAILS_PER_RUN", "5"))      # scholarships researched per run
DETAILS_TTL_DAYS = int(os.getenv("DETAILS_TTL_DAYS", "30"))    # re-check details after N days
MAX_FETCHES = int(os.getenv("MAX_FETCHES", "6"))               # page reads per scholarship
DETAILS_SEARCHES = int(os.getenv("DETAILS_SEARCHES", "4"))     # extra searches per scholarship

# ---- Eligibility Agent
ELIGIBILITY_PER_RUN = int(os.getenv("ELIGIBILITY_PER_RUN", "5"))

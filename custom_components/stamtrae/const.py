"""Konstanter for Stamtræ."""

DOMAIN = "stamtrae"
APP_URL = "/stamtrae-app"
PANEL_URL_PATH = "stamtrae"
STORAGE_DIR = "stamtrae"
VERSION = "1.0.1"

USER_AGENT = "Stamtrae-HomeAssistant/" + VERSION + " (github.com/amigoogfutte/Stamtrae)"
WIKITREE_API = "https://api.wikitree.com/api.php"
WIKITREE_APP_ID = "Stamtrae-HA"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"

# Hvor ofte der udforskes automatisk (timer), og hvor mange opslag pr. gang
UDFORSK_HVER_TIME = 6
MAKS_OPSLAG_PR_KOERSEL = 60
GENTJEK_DAGE = 30          # en person der ikke gav fund, prøves igen efter så mange dage
SLAEGT_GENTJEK_DAGE = 14   # slægtninge til en fundet person hentes igen efter så mange dage
MIN_SCORE = 60             # forslag under denne sikkerhed vises ikke

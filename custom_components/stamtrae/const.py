"""Konstanter for Stamtræ."""

DOMAIN = "stamtrae"
APP_URL = "/stamtrae-app"
PANEL_URL_PATH = "stamtrae"
STORAGE_DIR = "stamtrae"
VERSION = "2.0.0"

USER_AGENT = "Stamtrae-HomeAssistant/" + VERSION + " (https://github.com/amigoogfutte/Stamtrae) aiohttp"
WIKITREE_API = "https://api.wikitree.com/api.php"
WIKITREE_APP_ID = "Stamtrae-HA"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://da.wikipedia.org/w/api.php"
AVISER_API = "https://labs.statsbiblioteket.dk/labsapi/api/aviser/export/fields"  # Det Kgl. Bibliotek, åbent API for aviser over 140 år
AVISER_SIDE = "https://www2.statsbiblioteket.dk/mediestream/avis"
NOMINATIM_API = "https://nominatim.openstreetmap.org/search"  # stednavne til kortet, højst ét opslag i sekundet
LEX_API = "https://lex.dk/api/v1/search"

# Hvor ofte der udforskes automatisk (timer), og hvor mange opslag pr. gang
UDFORSK_HVER_TIME = 6
MAKS_OPSLAG_PR_KOERSEL = 300
GENTJEK_DAGE = 30          # en person der ikke gav fund, prøves igen efter så mange dage
SLAEGT_GENTJEK_DAGE = 14   # slægtninge til en fundet person hentes igen efter så mange dage
GREN_GENERATIONER = 8      # hvor mange generationer der hentes, når en hel gren tilbydes

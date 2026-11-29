# TheTVDB v4

Medusa uses the authenticated [TheTVDB v4 API](https://thetvdb.github.io/v4-api/).
Existing TVDB series IDs, episode IDs, library entries, and `tvdb` identifiers stay
unchanged. The legacy API and Plex proxy are no longer used.

## Project access

TheTVDB offers a [free project license with attribution for eligible projects](https://www.thetvdb.com/api-information/signup).
Under that model, Medusa users do not need individual subscriptions or subscriber
PINs. The project's maintainer must obtain a v4 key approved for Medusa's usage;
legacy keys cannot be used with v4. See the [key application instructions](https://support.thetvdb.com/kb/faq.php?id=81).

This migration does not include an approved Medusa project key. Before release,
obtain approval and validate the migration against the live service. Until a
project key is supplied, TVDB requests report a configuration error; other
metadata providers remain available.

For development or a deployment with an approved key, enter it under
**Settings > General > TheTVDB v4 project API key**, save, and retry the operation.
Leave **TheTVDB subscriber PIN** blank for a licensed project key. The optional PIN
field supports subscriber-funded project keys, which require each user's own PIN
in addition to the project key. A subscriber PIN alone is not an API key.
Credentials use Medusa's existing configuration encryption setting and are omitted
from TVDB login request logs. Do not include keys, PINs, or bearer tokens in bug
reports or test fixtures.

## Attribution

Metadata provided by [TheTVDB](https://thetvdb.com/). Please consider adding missing
information or subscribing.

The same attribution and direct link appear beside the TVDB key in General
settings. TheTVDB's [attribution requirement](https://www.thetvdb.com/api-information)
says the credit must be displayed to end users viewing its metadata, but does
not prescribe a footer or explicitly accept a settings-only placement. Confirm
this placement with TheTVDB when obtaining approval for Medusa's free key.

## Compatibility and validation

The adapter translates v4 responses into Medusa's existing series, episode,
artwork, and actor structures. It supports aired and DVD ordering, special
season zero, translations, paginated episode/update feeds, and token renewal.
Libraries older than the API's 90-day update window receive a full refresh.

Generated Kodi TVDB episode guides now use a JSON ID map supported by current
Kodi scrapers (Kodi 19 and later), instead of embedding a legacy TVDB login URL
and key. Older Kodi scrapers may need upgrading. Existing NFO files are not
rewritten solely by installing this change.

Automated tests mock HTTP responses from the documented v4 contract. They cannot
confirm a key's licensing, approval, quota, or real-server behavior. Before
release, use an approved key to search for and add a show, refresh an existing
show, verify a non-English show and DVD ordering, download series/season artwork,
and run the scheduled updater. Verify that user subscriptions are unnecessary
with Medusa's licensed project key.

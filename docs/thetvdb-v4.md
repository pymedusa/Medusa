# TheTVDB API versions

Choose **v2** or **v4** under **Settings > General > TheTVDB API version**, then
save. The choice applies to all TVDB shows. Existing series IDs, episode IDs,
library entries, and `tvdb` identifiers stay unchanged when switching versions.
Cached show clients use the selected API on their next access; an operation
already in progress may finish with its existing client.

**v2 is the default** and continues to connect directly to TheTVDB with Medusa's
existing key. The Plex-hosted proxy and its fallback controls have been removed.
V2 does not require a v4 project key or subscriber PIN.

## V4 project access

TheTVDB offers a [free project license with attribution for eligible projects](https://www.thetvdb.com/api-information/signup).
Under that model, Medusa users do not need individual subscriptions or subscriber
PINs. The project's maintainer must obtain a v4 key approved for Medusa's usage.
See the [key application instructions](https://support.thetvdb.com/kb/faq.php?id=81).

Medusa does not include a v4 project key yet. V4 is optional for deployments with
their own approved key; obtaining a bundled Medusa key is a separate follow-up.
Saving a v4 selection requires a nonempty project key. An existing configuration
that selects v4 without a key starts with v2 instead. V2 remains available
independently and requires no additional setup.

Enter an approved key under **TheTVDB v4 project API key**, save, and retry the
operation. Leave **TheTVDB subscriber PIN** blank for a licensed project key. The
optional PIN field supports subscriber-funded project keys, which require each
user's own PIN in addition to the project key. A subscriber PIN alone is not an
API key.

Credentials use Medusa's existing configuration encryption setting and are omitted
from v4 login request logs. Do not include keys, PINs, or bearer tokens in bug
reports or test fixtures.

## Attribution

Metadata provided by [TheTVDB](https://thetvdb.com/). Please consider adding missing
information or subscribing.

The same attribution and direct link appear beside the TVDB settings in General.
TheTVDB's [attribution requirement](https://www.thetvdb.com/api-information) says the
credit must be displayed to end users viewing its metadata, but does not prescribe
a footer or explicitly accept a settings-only placement. Confirm this placement
with TheTVDB when obtaining approval for Medusa's free key.

## Compatibility and validation

The v4 adapter supports aired and DVD ordering, special season zero,
translations, artwork, cast, paginated episode/update feeds, and token renewal.
Libraries older than the v4 API's 90-day update window receive a full refresh.

When v4 is selected, generated Kodi TVDB episode guides use a JSON ID map
supported by current Kodi scrapers (Kodi 19 and later). Older scrapers may need
upgrading. V2 retains its existing episode guide format. Existing NFO files are
not rewritten solely by installing this change.

Automated tests mock HTTP responses from the documented API contracts; live v4
validation remains outstanding. When adding Medusa's approved project key, use
it to search for and add a show, refresh an existing show, verify a non-English
show and DVD ordering, download series/season artwork, and run the scheduled
updater. Verify that the project key works without user subscriptions and that
switching back to v2 retains the existing library.

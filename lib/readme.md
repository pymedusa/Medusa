## lib
Folder | Package | Version / Commit | Used By | Notes / Modules
:----: | :-----: | :--------------: | :------ | :--------------
lib | **`native`** | - | `pymediainfo` | **Not a package**
lib | **`pytvmaze`** | [2.0.7](https://pypi.org/project/pytvmaze/2.0.7/) | **`medusa`** | **Modified**: [#1706](https://github.com/pymedusa/Medusa/pull/1706)
lib | `rtorrent-python` | [0.2.9](https://pypi.org/project/rtorrent-python/0.2.9/) | **`medusa`** | Module: `rtorrent`<br>**Modified**: [commit log](https://github.com/pymedusa/Medusa/commits/master/lib/rtorrent)
lib | **`send2trash`** | [1.5.0](https://pypi.org/project/Send2Trash/1.5.0/) | **`medusa`** | **Modified**: Applied [hsoft/send2trash#33](https://github.com/hsoft/send2trash/pull/33)
lib | **`shutil_custom`** | - | **`medusa`** | **Custom**
lib | **`simpleanidb`** | pymedusa/[5d26c8c](https://github.com/pymedusa/simpleanidb/tree/5d26c8c146891225c05651821ef34ced0c118221) | **`medusa`** | -
lib | **`traktor`** | - | **`medusa`** | **Custom**
lib | **`imdbpie`** | [5.8.4](https://pypi.org/project/imdbpie/5.8.4/) | **`medusa`** | **Modified** for [Medusa’s IMDb lookups and diagnostics](#imdbpie).
lib | **`boto`** | 2.48.0 | **`imdbpie`** | **Custom**
lib | **`knowit`** | 0.5.11 | **`medusa`** | **Custom**
lib | **`trakit`** | 0.2.5 | **`knowit`** | **Custom**
lib | **`guessit`** | [4.5.5](https://pypi.org/project/guessit/4.5.5/) | **`medusa`** | **Modified**<br>`rules/properties/episodes.py` limits `RemoveWeakIfMovie` to the path component containing the year so a series folder cannot suppress an episode number in the filename.<br>Medusa applies `medusa/name_parser/rules/expected_patch.py` before configuring GuessIt to preserve punctuation in expected titles and release groups such as `11.22.63` and `20-40`.
lib | **`future`** | 1.0.0 | **`medusa`** | **Custom**

### IMDbPie

<details>
<summary><strong>Medusa’s local changes and upgrade checks</strong></summary>

Start with [IMDbPie 5.8.4](https://github.com/richardARPANET/imdb-pie/tree/2518fb6de2fd8d84d19eb535eb4fe682c49d15ee) when comparing the bundled client with upstream.
Upstream moved metadata and charts to GraphQL. Medusa’s GraphQL requests include a client name and require no authentication.
Medusa bundles the client and its dependencies. No separate installation is required.

IMDbPie still inherits from [`Auth`](imdbpie/auth.py), which imports bundled `boto` 2.48.0. Medusa keeps it for legacy compatibility.
Upstream 5.8.4 uses [`botocore` for AWS signing](https://github.com/richardARPANET/imdb-pie/blob/5.8.4/src/imdbpie/auth.py#L10-L12).
The GraphQL lookups use neither signer. If the legacy signer is retired, remove the import and inheritance before dropping `boto`.

#### Original network

IMDbPie’s switch to GraphQL introduced a regression for Medusa. [IMDbPie 5.8.4 returns distributor credits](https://github.com/richardARPANET/imdb-pie/blob/2518fb6de2fd8d84d19eb535eb4fe682c49d15ee/src/imdbpie/graphql.py#L1344-L1377) but dropped `distribution[].isOriginalAiring`, the flag Medusa used to populate `network`.
[Medusa’s IMDb indexer](../medusa/indexers/imdb/api.py) has a **best-effort compatibility layer** to recover the original broadcaster from IMDb alone.

**Prefer a missing network to a wrong attribution.** Check TV credits in the series premiere year and first country of origin. A later season can change networks, and even an original broadcast credit can name a syndicator.

- Accept a single eligible company explicitly credited with the original broadcast on the series.
- Otherwise, require a single eligible broadcaster on the series. The broadcaster’s IMDb company ID must match the one on S01E01. Give an explicit pilot credit priority over unmarked pilot credits.
- [IMDb treats unmarked TV stations as original broadcasters](https://help.imdb.com/article/contribution/submission-guides/distributors/GCHNREKPB84SNN33). Use that inference only to fill a blank. Skip competing companies, missing IDs and matches based on a name alone.

New shows can have incomplete credits, and IMDb can change its labels or response structure. Recheck the rules and [network tests](../tests/indexers/test_imdb_api.py) when that happens. Keep the *Chernobyl* match, the deliberate misses and the [saved-network protections](../tests/test_series_imdb_metadata.py) covered.

At `DEBUG`, Medusa logs the title and IMDb ID, market and year when available, and the match source or reason for skipping. A pilot lookup includes its episode ID. A separate line explains when a different inferred network was rejected to protect a saved value. Failed requests still use warnings.

If IMDbPie restores a reliable original-broadcast field, prefer it. If another indexer offers a more reliable match than maintaining these rules, consider retiring this layer and filling only a missing `network` from a verified match for the same show. IMDb would remain primary. That change is outside this patch.

#### Other local changes

When updating the bundle, check these local differences and their callers.

- **Show and episode descriptions.** Keep the text when IMDb omits a plot ID. The indexer maps both series and episode plots to Medusa’s `overview`. The IMDb recommendation cache uses a separate `imdb_graphql` namespace so older cached defaults cannot overwrite saved data.
- **Partial failures.** Upstream returns usable GraphQL data without passing field errors to the caller. The bundled `Imdb._graphql` calls `_report_partial_errors` before returning data. [Medusa’s override](../medusa/imdb.py) groups field paths into a warning for the affected show, recommendation or chart. Normal missing optional values without errors stay quiet. The override also identifies fields to preserve on refresh, and rejects errors in episode identities or the credit list. Keep raw responses out of exceptions and handle a missing response from the indexer session.
- **Partial updates.** In `graphql.py`, keep missing or null values distinct from explicit zeroes, empty lists and empty text in `title_base`, `Fetcher._ratings`, `Fetcher.title_genres` and `Fetcher._plot`. Medusa’s `get_title_metadata` filters out missing and failed fields before applying defaults. Shows and recommendations retain the previous values for the same IMDb ID. A failed poster download also keeps the previous image.
- **Field errors.** Keep a usable start year when the end year fails, and keep the other plot source when one fails. A missing release country does not invalidate a premiere date. A reported error without a field path still prevents long-term caching of the affected recommendation.
- **Episode listings.** In `graphql.py`, `Fetcher.connection` rejects missing or truncated listings. `Fetcher.title_episodes` accepts a confirmed empty list and rejects entries without usable IDs. Keep unnumbered IDs available to [Medusa’s IMDb indexer](../medusa/indexers/imdb/api.py) before filtering by season. [Series](../medusa/tv/series.py) uses the same listing for import and deletion checks. A saved episode that lost its numbering must survive even if a different ID claims its slot.
- **Episode details.** Count preceding seasons when calculating absolute numbers. Keep `limit=None` in the detailed lookup so the client returns the entire paginated season. Only match dates, names, plots, ratings, votes and thumbnail URLs to the same episode ID. An unavailable title alone must not invalidate a numbered episode.
- **Artwork, cast and charts.** `Fetcher.title_images` and `full_image` preserve image language IDs for poster selection. Skip incomplete related credits without losing the poster or other cast members. `nodes`, `texts` and `Fetcher.chart` skip null items and ranks without IDs so a partial chart remains usable.
- **Localised search.** Medusa keeps `iter_title_names` in its own [IMDb client](../medusa/imdb.py). When the title sample is incomplete, it requests the `akas` connection directly. Matching aliases should not depend on a successful lookup of alternate cuts.

For the next upgrade, compare `auth.py`, `imdbpie.py` and `graphql.py` with the new release. Keep `_broadcast_credit` and `_original_network` together in the indexer. Keep logging in Medusa. If query names, aliases or paths change, check `TitleCore`, `Chart`, `TitleCompanyCredits`, `TitleEpisodes` and the `conn` alias in the override. If upstream exposes field errors directly, adapt the override to that API and drop the local hook. Otherwise, preserve the call to `_report_partial_errors(query, variables, data, errors)` before returning partial data.

Run `python -m pytest tests/test_imdb.py tests/indexers/test_imdb_api.py tests/test_series_imdb_metadata.py tests/test_imdb_metadata_persistence.py tests/test_generic_update_queue.py tests/test_episode_zero_cleanup.py` to verify these contracts.

</details>

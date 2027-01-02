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
lib | **`imdbpie`** | [5.8.4](https://pypi.org/project/imdbpie/5.8.4/) | **`medusa`** | **Modified**: `auth.py` uses the bundled `boto` Signature V4 handler instead of `botocore`. Uses Medusa's pinned `requests` and `attrs`.
lib | **`boto`** | 2.48.0 | **`imdbpie`** | **Custom**
lib | **`knowit`** | 0.5.11 | **`medusa`** | **Custom**
lib | **`trakit`** | 0.2.5 | **`knowit`** | **Custom**
lib | **`guessit`** | [4.5.5](https://pypi.org/project/guessit/4.5.5/) | **`medusa`** | **Modified**<br>`rules/properties/episodes.py` limits `RemoveWeakIfMovie` to the path component containing the year so a series folder cannot suppress an episode number in the filename.<br>Medusa applies `medusa/name_parser/rules/expected_patch.py` before configuring GuessIt to preserve punctuation in expected titles and release groups such as `11.22.63` and `20-40`.
lib | **`future`** | 1.0.0 | **`medusa`** | **Custom**

### Updating `imdbpie`

Install the new version without its dependencies, using [uv](https://docs.astral.sh/uv/) from the repository root:

```sh
uv pip install --target lib --no-deps --upgrade imdbpie==<version>
git diff lib/imdbpie/auth.py
git restore lib/imdbpie/auth.py lib/imdbpie/LICENSE
rm -r lib/imdbpie-*.dist-info lib/.lock
```

The released `auth.py` imports `botocore`, which is not bundled, so Medusa does not start without restoring the modified file.
Check the diff first, and port any other upstream changes to it.

Update the version in the table above and run `pytest tests/test_imdb.py tests/indexers`. The tests use canned responses,
so also load a show from IMDb to detect changed response fields.

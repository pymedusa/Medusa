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
lib | **`imdbpie`** | [5.8.1](https://pypi.org/project/imdbpie/5.8.1/) | **`medusa`** | **Modified** for [public Unicode suggestions](https://github.com/richardARPANET/imdb-pie/pull/32) and alternate title lookup. Metadata requests use the bundled `boto` Signature V4 handler. Uses Medusa's pinned `requests` and `attrs`.
lib | **`boto`** | 2.48.0 | **`imdbpie`** | **Custom**
lib | **`knowit`** | 0.5.11 | **`medusa`** | **Custom**
lib | **`trakit`** | 0.2.5 | **`knowit`** | **Custom**
lib | **`guessit`** | 4.1.0 | **`medusa`** | **Custom**<br>Downstream patches:<br>- `monkeypatch.py`: Match.value list-copy guard ([guessit#822](https://github.com/guessit-io/guessit/issues/822))<br>- `medusa/name_parser/rules/expected_patch.py`: `expected_title` / `expected_group` keep original punctuation (GuessIt 3.x value semantics; GuessIt 4.1.0 otherwise space-collapses values like `11.22.63` → `11 22 63`). Applied before `default_api.configure`. Prefer proposing upstream rather than editing vendored `rules/common/expected.py` on renewals.
lib | **`future`** | 1.0.0 | **`medusa`** | **Custom**

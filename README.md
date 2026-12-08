# zotero-maintenance

Command-line tools for auditing and batch-editing a Zotero library through the [Zotero Web API](https://www.zotero.org/support/dev/web_api/v3/start), with [CrossRef](https://api.crossref.org) used to look up DOIs and missing bibliographic fields. They cover jobs the Zotero desktop app and its plugins do not do well in bulk: reporting on a large collection tree, finding DOIs, filling in volume, issue and pages, tidying attachments and tags, and checking a reference list against the library.

Every command that writes to the library first shows what it will change, saves the full list to a CSV, and then asks you to type a confirmation phrase. Each also accepts `--dry-run`, which stops after the report. Writes are sent 50 objects at a time with Zotero's version checks, so an item changed elsewhere since it was read is reported as a conflict rather than overwritten. Even so, back up the library before running anything that writes to it.

## Install

The package needs Python 3.11 or later and is managed with [uv](https://docs.astral.sh/uv/):

```bash
git clone git@github.com:dfalster/zotero-maintenance.git
cd zotero-maintenance
uv sync
uv run zotmaint --help
```

To have `zotmaint` on your path everywhere, install it as a tool with `uv tool install --editable .`.

## Credentials

No credentials are stored in this repository, and `.gitignore` blocks the usual places they might be left (`config.toml`, `zotero_config.py`, `.env`). The commands read them from environment variables first and then from a private config file at `~/.config/zotero-maintenance/config.toml` (override the location with `ZOTERO_MAINTENANCE_CONFIG`):

```toml
api_key = "your-zotero-api-key"
user_id = 1234567                # optional; looked up from the key when absent
email   = "you@example.org"      # optional; sent to CrossRef to join its polite pool
```

Create the key at <https://www.zotero.org/settings/keys> with read and write access to your personal library, and keep the file private with `chmod 600`. The equivalent environment variables are `ZOTERO_API_KEY`, `ZOTERO_USER_ID` and `ZOTERO_EMAIL`. Run `uv run zotmaint whoami` to check that the key works and to see what it is allowed to do.

## Commands

Reports and CSVs go to `./output/` with a timestamp in the file name, or wherever `--out-dir` points; that folder is ignored by git. Every command takes `--dry-run` (`-n`), `--yes` (`-y`, which skips the typed confirmation for scripted use) and `--help`.

| Command | What it does | Writes? |
|---|---|---|
| `whoami` | Shows the account the API key belongs to and its permissions | no |
| `audit` | Collection tree with item counts, empty collections, unfiled items, and the most common combinations of collections that share items | no |
| `find-dois` | Searches CrossRef for items with no DOI and adds the confident matches | DOI field |
| `fill-metadata` | Fills missing volume, issue and pages from CrossRef for items that have a DOI | those fields only |
| `tag-internal-pdfs` | Tags PDFs still held in Zotero's own storage so ZotMoov can move them | adds a tag |
| `snapshots` | Lists web-page snapshots and can delete them, either all or only those whose parent also has a PDF | deletes attachments |
| `delete-tags` | Deletes the tags you name (`--tag`), tags matching a glob (`--pattern`), or every tag (`--all`) | removes tags |
| `check-refs` | Checks a CSV of references against the library and can file the matches in a collection | collections |
| `add-items` | Creates items from a JSON file of Zotero records, skipping any already in the library | new items |
| `clean-storage` | Removes local `storage/` folders that hold only a full-text cache after ZotMoov has moved their PDFs | local files |

### Finding DOIs

`find-dois` searches CrossRef on title, first author and year. CrossRef's own relevance score cannot be compared from one query to the next, so the command grades each match by how closely the returned title agrees with the Zotero title and whether the first author and year (within one year) also agree. A match is *high* confidence when the titles are near-identical and the author or year agrees, *low* when the titles are similar but less certain, and *poor* otherwise. When a found DOI is already on another item in the library, the match is marked `duplicate?`, because the two records are probably the same paper. You choose whether to apply the high-confidence matches alone or the low ones as well, so read the CSV before taking the second option.

```bash
uv run zotmaint find-dois --limit 50 --dry-run   # try it on a few items first
uv run zotmaint find-dois
```

### Moving PDFs out of Zotero storage

The three commands below go together. Tag the PDFs, move them with ZotMoov filtered on that tag, and then remove the tag and the folders left behind.

```bash
uv run zotmaint tag-internal-pdfs            # adds the tag "to-move"
# … move the files in ZotMoov …
uv run zotmaint delete-tags --tag to-move
uv run zotmaint clean-storage --dry-run      # close Zotero first
uv run zotmaint clean-storage
```

### Checking a reference list

`check-refs` reads a CSV with a `title` column and, optionally, `label`, `doi`, `author` and `year`. Zotero's search does not index the DOI field, so the command finds candidates by title words and then accepts one when its DOI matches or its title is near-identical. With `--collection` it also adds the items it found to that collection, given by key, by name or by a `Parent/Child` path, and `--create` makes the collection if it does not exist.

```bash
uv run zotmaint check-refs examples/within-group-centering/refs.csv
uv run zotmaint check-refs examples/within-group-centering/refs.csv \
    --collection "within-group centering" --create
```

### Adding items

`add-items` takes a JSON array of Zotero item records, in the same form the API returns under `data`. Each record needs at least `itemType` and `title`, and a creator without a `creatorType` is taken to be an author. Items already in the library, matched by DOI or title, are skipped unless you pass `--allow-duplicates`. See `examples/within-group-centering/items.json`.

```bash
uv run zotmaint add-items examples/within-group-centering/items.json --dry-run
```

## Development

```bash
uv run pytest            # offline unit tests
uv run pytest --live     # also round-trips a throwaway item through the real library
uv run ruff check .
```

The live test creates a collection and an item whose names start with `zotmaint-live-test`, tags, edits and files the item, and then deletes both. It needs a key with write access, and it leaves nothing behind unless it is interrupted, in which case you can delete anything with that prefix by hand.

## History

These began as separate scripts written with Claude in early 2026 and were rebuilt as a package in December 2026. The rebuild moved credentials out of the code and added a shared API client with retries, back-off and batched writes. It also fixed the detection of edit conflicts (Zotero reports them as HTTP 412, which the scripts did not catch) and the DOI check in the reference lookup, which had never matched because Zotero's search does not cover the DOI field. Finally, `delete-tags`, which used to remove every tag in the library, now deletes only the tags you name unless you pass `--all`.

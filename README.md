# zotero-maintenance

> **A personal tool, shared as is.** This is open for you to read, copy and try, but there is no support: issues are switched off, and I cannot promise fixes or answers. It writes to your Zotero library, so take a backup first (`zotmaint backup`) and use `--dry-run` before anything that changes data. The software is provided without warranty of any kind (see the MIT licence), and I am not responsible for lost or altered data. It is not affiliated with or endorsed by Zotero, Elsevier, CrossRef or OpenAlex, whose services it calls under their own terms.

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
elsevier_api_key = "..."         # optional; lets fill-abstracts ask ScienceDirect and Scopus
bibs = ["~/path/to/refs.bib"]    # optional; local .bib files whose citation keys stay in sync
```

Create the key at <https://www.zotero.org/settings/keys> with read and write access to your personal library, and keep the file private with `chmod 600`. The equivalent environment variables are `ZOTERO_API_KEY`, `ZOTERO_USER_ID`, `ZOTERO_EMAIL`, `ELSEVIER_API_KEY` and `ZOTERO_BIBS` (a colon-separated list). A scheduled job does not see your shell environment, so put anything it needs in the config file. Run `uv run zotmaint whoami` to check that the key works and to see what it is allowed to do.

## Commands

Reports and CSVs go to `./output/` with a timestamp in the file name, or wherever `--out-dir` points; that folder is ignored by git. Every command takes `--dry-run` (`-n`), `--yes` (`-y`, which skips the typed confirmation for scripted use) and `--help`.

| Command | What it does | Writes? |
|---|---|---|
| `whoami` | Shows the account the API key belongs to and its permissions | no |
| `audit` | Collection tree with item counts, empty collections, unfiled items, probable duplicates, and the most common combinations of collections that share items | no |
| `find-dois` | Searches CrossRef for items with no DOI and adds the confident matches | DOI field |
| `fill-metadata` | Fills missing volume, issue and pages from CrossRef for items that have a DOI | those fields only |
| `pin-citekeys` | Pins citation keys from `.bib` files onto matching items (as `Citation Key:` in Extra) so Better BibTeX keeps them | Extra field |
| `sync-citekeys` | Checks that the keys in your local `.bib` files match the keys pinned in Zotero, and lists the renames needed | no |
| `routine` | Runs a backup, then only the steps that add data, then reports; this is what the schedule runs | adds data |
| `schedule` | Installs, removes or checks a weekly macOS job that runs `routine` | a launchd job |
| `attach-pdfs` | Matches a folder of PDFs to existing items by DOI, ISBN or title, and attaches them through the desktop app (`--apply`) or writes a script to paste into Zotero | new attachments |
| `backup` | Saves a JSON export of the whole library, metadata only | no |
| `fix-title-case` | Converts ALL-CAPS titles to sentence case, keeping known acronyms | title field only |
| `fill-dates` | Fills empty publication dates from CrossRef, by DOI or by a confident title match | date field only |
| `fill-abstracts` | Fills empty abstracts for items that have a DOI, trying OpenAlex, then CrossRef, then (with a key) ScienceDirect and Scopus; can mark items that no source covers as "No abstract" | abstract field only |
| `snapshots` | Lists web-page snapshots and can delete them, either all or only those whose parent also has a PDF | deletes attachments |
| `delete-tags` | Deletes the tags you name (`--tag`), tags matching a glob (`--pattern`), or every tag (`--all`) | removes tags |
| `check-refs` | Checks a CSV of references against the library and can file the matches in a collection | collections |
| `add-items` | Creates items from a JSON file of Zotero records, skipping any already in the library | new items |

### Duplicates in the audit

`audit` also lists probable duplicates among the top-level items: two records that carry the same DOI, or that share a normalised title *and* the same year. The DOI test is certain; the title test is a hint, because reprints, corrections and chapters of a book reuse a title legitimately, so a different year keeps them apart. Each item appears in one group only, DOI matches first, and the same rows are written to a CSV beside the report. Nothing is merged or deleted: Zotero's own duplicate check (right-click ▸ Merge Items) is the place to act on them.

### Finding DOIs

`find-dois` searches CrossRef on title, first author and year. CrossRef's own relevance score cannot be compared from one query to the next, so the command grades each match by how closely the returned title agrees with the Zotero title and whether the first author and year (within one year) also agree. A match is *high* confidence when the titles are near-identical and the author or year agrees, *low* when the titles are similar but less certain, and *poor* otherwise. When a found DOI is already on another item in the library, the match is marked `duplicate?`, because the two records are probably the same paper. You choose whether to apply the high-confidence matches alone or the low ones as well, so read the CSV before taking the second option.

```bash
uv run zotmaint find-dois --limit 50 --dry-run   # try it on a few items first
uv run zotmaint find-dois
```

### Abstracts

`fill-abstracts` looks up each empty abstract by DOI. OpenAlex goes first, in batches of 50, with the text rebuilt from its inverted index. CrossRef is tried next, and then Elsevier when `elsevier_api_key` is set: ScienceDirect for Elsevier-published DOIs and Scopus for the rest. Elsevier withdrew its abstracts from OpenAlex and CrossRef, so it is the only route for many of those papers. Its entitlement comes from your institution's network, so run that step on campus or over the VPN. An authorisation failure or a quota stop ends the Elsevier step without writing anything for the papers it did not reach.

OpenAlex sometimes holds a wrong abstract against a DOI, so an abstract that shares no content word with the item's title is held back and listed in the CSV with status `check`. With `--mark-none` an item that every source has genuinely failed to cover gets the abstract "No abstract", which stops later runs from searching for it again. The marker is only written when OpenAlex, CrossRef and Elsevier were all searched, so a missing key never hides an item. Use `--recheck-none` to search the marked items again, for example after adding a new source. Items without a DOI cannot be looked up and stay unmarked.

### Citation keys

Better BibTeX keeps its generated keys in its own database, so they differ between machines unless they are pinned, and pinning means writing `Citation Key: Falster-2018a` into the item's Extra field. `pin-citekeys` does that from your `.bib` files: it matches each entry to a library item by DOI, or by a near-identical title with a year within one, and pins the key. It never replaces a key that is already pinned unless you pass `--overwrite`, because Zotero is treated as the source of truth, and a key already used by another item is skipped. `sync-citekeys` is the read-only check that follows. It reports entries not yet pinned, entries missing from Zotero, and keys that differ, and it prints the renames to make in the `.bib` file. It exits with status 1 when anything is out of sync.

```bash
uv run zotmaint pin-citekeys --dry-run path/to/refs.bib
uv run zotmaint sync-citekeys            # uses `bibs` from the config file
```

### Dates and titles

`fill-dates` fills an empty date from CrossRef, by DOI or else by a title search whose title and first author both agree. `fix-title-case` converts titles written entirely in capitals to sentence case. It keeps a list of acronyms and restores proper nouns, Latin family names and the taxon after "genus" or "section", but it cannot recognise a species name that appears only in capitals, so read the CSV, and use `--only-key` to fix one item.

### Running it weekly

`routine` is the unattended sequence: a backup, then `fill-dates`, `fill-metadata`, `fill-abstracts` with the marker, `pin-citekeys`, a `find-dois` report, `sync-citekeys` and an audit. It only adds data. It never deletes anything or overwrites a field that has a value, and it only reports DOI matches, because a wrong DOI is harder to spot than a blank one. Each step's full output goes to a timestamped log in the output folder, the terminal gets one line per step, and the four newest backups are kept. `snapshots`, `delete-tags` and `fix-title-case` are left out because they need a human decision.

```bash
uv run zotmaint routine --dry-run             # try it first
uv run zotmaint schedule install --weekday 5 --hour 7     # Fridays at 07:00
uv run zotmaint schedule status
uv run zotmaint schedule remove
```

The job is a macOS launchd agent, so a Mac that is asleep at the set time runs it on wake. The command works through the Zotero web service, so the desktop app does not need to be running, although it only picks up the changes when it next syncs.

### Attaching PDFs to existing items

`attach-pdfs FOLDER` identifies each PDF from its content, not its file name: a DOI in the first pages, an ISBN in the text or the file name, the PDF's own title, or a library title found on the first page. It lists what it matched, skips items that already have a PDF (unless you pass `--force`), and flags anything ambiguous or unmatched. It needs `pdftotext` and `pdfinfo` (`brew install poppler`).

With `--apply` it attaches the files through the Zotero desktop app's local API (Zotero 10 or later, with the app running), and this matters if you sync files over WebDAV: the web API would upload to zotero.org storage, which a WebDAV setup never reads, whereas the desktop app stores each file and syncs it like any other attachment. The first time, Zotero asks you to approve a key; it is saved in `~/.config/zotero-maintenance/local_api_key` with mode 600. Without `--apply` the command writes a short script for Zotero's Tools ▸ Developer ▸ Run JavaScript window instead, which works on earlier versions.

```bash
uv run zotmaint attach-pdfs ~/Downloads/pdfs              # report, and a script on the clipboard
uv run zotmaint attach-pdfs ~/Downloads/pdfs --apply      # attach directly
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

These began as nine standalone scripts written with Claude in early 2026 and were rebuilt as one package in December 2026. The rebuild moved credentials out of the code and added a shared API client with retries, back-off and batched writes. It also fixed the detection of edit conflicts (Zotero reports them as HTTP 412, which the scripts did not catch) and the DOI check in the reference lookup, which had never matched because Zotero's search does not cover the DOI field. `delete-tags`, which used to remove every tag in the library, now deletes only the tags you name unless you pass `--all`. The commands that tagged PDFs for ZotMoov and cleaned its leftover folders were removed when PDFs went back to being stored files synced over WebDAV.

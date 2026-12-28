# Music Super DeDuper

**Project folder:** `C:\Users\Jeremy\Scripts\Music-Super-DeDuper`  
**Configuration:** [`C:\Users\Jeremy\Scripts\Music-Super-DeDuper\app\shamusicclean\config.py`](./app/shamusicclean/config.py)

**Music folders** are separate from the project. At startup, both launchers prompt for the source
folder to analyze and the collection destination; press Enter to keep the displayed default. The
`SAMPLES` and `DUPLICATES` folders are placed alongside the selected collection destination:
- Source: new music to analyze
- Collection: winners, `SOT.sqlite` and `SOT_Reports`
- Samples: removed samples and their reports
- Duplicates: duplicate copies moved out of Collection

Main menu: **[1] Remove Samples**, **[2] Process Music**, **[3] Dedupe Collection**,
**[4] Acoustic Fingerprint Settings**, **[0] Quit**.
The actions run separately. Remove Samples scans IMPORT and COLLECTION together, then previews samples
from both before moving any. Run it before Process Music. **Process Music treats every readable file left
in IMPORT as music**, including samples you skipped.

## First step: unlock and unblock
On Windows, each menu action first clears the read-only attribute and removes the `Zone.Identifier` download
block from supported music files (`.mp3 .flac .m4a .aac .wav .aiff`), including subfolders: Remove Samples
in IMPORT and COLLECTION, Process Music in IMPORT and COLLECTION, and Dedupe Collection in COLLECTION.
Other files and other alternate streams are not changed.
This happens before the preview and stays done even if you cancel. Files held open by another program must
be closed there; a permission error stops the action.

## Second step: scan
Each action scans the supported files before making sample or duplicate decisions. The scan checks the
audio header, duration, size and available tags (artist, title, album, genre). When no specific header
matches, it uses Mutagen to read the duration and relies on the filename extension for the type.
Process Music and Dedupe Collection also read bitrate and the three audio hashes; unchanged COLLECTION
files reuse cached values from `SOT.sqlite`. Unreadable audio, missing or nonpositive durations and
detected extension mismatches are listed for review and left in their original folders.

## [1] Remove Samples
Each scanned IMPORT and COLLECTION file is scored 0-100 with the SampleCleaner rules:
- Duration under 30 s: +40 to +70, with shorter files scoring higher; 30-45 s +25; over 45 and under 60 s +10; 60 s or longer -100.
- Production filename terms are grouped into categories (sample/loop, drums, instruments, effects and kits): +15 per category, at most +30. Instrument wording adds +15.
- A folder below IMPORT or COLLECTION named like samples, loops, stems, one shots, fx, sound effects...: +25.
- Pack naming pattern (BPM/key plus instrument, including TxD patterns): +30. Sample-pack wording in album/title metadata: +20.
- A corroborated group of at least three numbered or BPM/key-labeled production files in one folder: +15 per member.
- Artist, album and genre missing: +5 each; a file under 100 KB: +5; artist and album both present: -20.

Categories: below 25 likely full song; 25-64 possible sample; 65+ high-confidence sample only with at
least two independent indicators (filename production terms, a sample folder, sample-pack metadata or a
corroborated sibling group). Short duration and filename pack patterns add score but are not independent
indicators by themselves.

**Song protection:** a file with both artist and album tags, or release wording in its filename or title
(remix, radio edit, extended mix, original mix, club mix, album version, single, DJ intro, official audio,
live, cover, instrumental, and related terms) is capped at 24 and never moved. Long tracks receive a strong
duration penalty; a long production file can offset it only when explicit sample/loop/stem wording is
corroborated by a production folder, sample-pack metadata or a sibling group.

After the scan, choose a level. **Choosing a level does not move files.**
- **h**: preview high-confidence samples only
- **p**: preview high-confidence and possible samples
- **n**: leave samples in IMPORT and COLLECTION and return to the main menu
- **q**: cancel

The preview shows every selected file, longest first, with its relative path, duration, score and reasons.
Labeled progress bars cover preparation, scanning, verification, moving and tag repair. A colored summary shows the category counts,
the final folder totals and whether the operation completed before returning to the main menu.
Check for songs and paths marked **REPLACE**.
Press **y** to move the entire selection, or **q** to cancel. In the browser, select **Move Samples**
and then **Confirm**, or use **Cancel**. No sample report is written unless you confirm the move.

Confirmed samples from the source go to the sibling `SAMPLES` folder, keeping their subfolders.
Samples from Collection go to `SAMPLES\COLLECTION`, also keeping their
subfolders, so matching relative paths in the two sources do not overwrite each other. A sample whose
relative path already exists at its destination replaces that file. A file changed since scan stays in
its source folder. Remove Samples does not check for duplicates, rank winners or use `SOT.sqlite`.

There is no undo. To check that no music got in, open
`SAMPLES\SampleCleaner-Reports\sample-scan-<timestamp>.csv`. It lists each attempted move with original
path, destination, duration, size, artist, album, category, score, indicators and status (`MOVED`,
`REPLACED` or `ERROR`), **sorted longest first**. Use the original path to move a song back manually.

## [2] Process Music: duplicate rule
Files are grouped in 4 steps and treated as duplicates only when all 4 hold (tags, filename, size and artwork are ignored):
1. same file type from the scan (`.mp3 .flac .m4a .aac .wav .aiff`)
2. length within 1 second
3. bitrate within 1 kbps
4. all 3 audio hashes match (up to 64 KiB centered at 10%, 50% and 90% of the audio payload)

A file without a readable bitrate or duration is never treated as a duplicate.
Currently, when the audio payload cannot be located (including AIFF files),
hashing falls back to the whole file. Different tags can therefore prevent
otherwise matching files from being recognized.

### Acoustic fingerprint review
An optional Chromaprint indicator catches likely same-recording files that do not meet the strict
duplicate rule above, including many re-encodes and files with different tags or extensions. Install
`fpcalc` (Chromaprint) and put it on `PATH`; a build with FFmpeg decoding support is recommended for
the supported formats. Fingerprints are generated locally; the app does not upload audio or contact
AcoustID. Without `fpcalc`, the regular duplicate checks still run and the preview explains that
fingerprint review was unavailable.

Use **[4] Acoustic Fingerprint Settings** from the main menu to enable/disable the indicator or choose
a minimum similarity from 80% to 98% (90% by default). The threshold controls which possible matches
are shown; it is a review cutoff, not proof that two recordings are identical.

Acoustic-only matches are explicitly labeled **REVIEW ONLY / KEEP BOTH**. They are excluded from
automatic winner moves, replacements, and duplicate archiving, so both files stay where they were
found. A CSV report is written to `COLLECTION\SOT_Reports\acoustic_matches_<timestamp>.csv`.
Strict duplicates continue to use the existing rules and confirmation flow. Fingerprints are cached
for unchanged Collection files in `SOT.sqlite`; Import files are fingerprinted on each scan.

## Choosing the winner
1. Highest bitrate
2. Most tags filled (any tag; artwork is not counted)
3. Embedded artwork
4. Largest file
5. Still tied: the file already in COLLECTION wins; between IMPORT files, the oldest modified file wins.

## What happens when you confirm Process Music
- New winners are moved to the top level of COLLECTION. IMPORT subfolders are not recreated, and emptied
  folders stay in IMPORT. Filenames are unchanged; if a name is already taken, the winner receives a
  Windows-style suffix such as ` (1)` or ` (2)` before its extension. The full preview lists planned
  destinations before confirmation.
- A better IMPORT winner replaces the matching COLLECTION file at the existing path and filename. **The old
  collection file is permanently deleted and cannot be restored.**
- **Duplicate losers are not deleted.** They stay in IMPORT, listed as review items, with the other
  unresolved files.
- Once winners are in COLLECTION, empty title/artist/album/genre tags are filled from the best-ranked
  matching file with each value. This can also update an existing COLLECTION winner. Existing values
  are never replaced; artwork is not copied. Tag repairs cannot be undone.
- Process Music does not remove duplicates already in COLLECTION. If a duplicate group includes
  multiple COLLECTION files, its IMPORT files stay in IMPORT for review.
- If there is at least one duplicate or replacement, `COLLECTION\SOT_Reports\duplicates_<timestamp>.csv`
  lists the planned actions, winning paths and reasons. It is written **before** the moves, so it does
  not prove that a run finished. The run journal is `COLLECTION\.super-deduper\<run id>\journal.json`.
- `COLLECTION\SOT.sqlite` caches the new winners **and existing COLLECTION files that pass the scan**.
  It stores paths, sizes, timestamps, file identity, duration, bitrate, checksums, audio hashes and
  WAV format details, plus run status. Files left in IMPORT or moved to SAMPLES are not indexed.

## [3] Dedupe Collection
This action scans supported audio files already in COLLECTION using the same duplicate rules and winner
ranking as Process Music. For each duplicate group, the best-ranked track stays in Collection; every
other copy is moved, not deleted, to its sibling `DUPLICATES` folder. If a filename already exists
there, the new copy gets a numbered suffix so the existing file is preserved. If a planned destination
becomes occupied after preview, the operation stops rather than overwriting it; scan again and review
the updated preview. This action does not process samples or change Remove Samples.
The collection database is updated to remove moved-file cache entries and refresh kept tracks.

## If a run stops part-way
If a processing action stops part-way while it is moving files (an error or a cancel), the run is marked
failed. Later actions using the database then stop with "An incomplete run needs recovery. Choose Undo
Last Operation." The menu has no Undo Last Operation option yet, so recovery must be done by hand using
the run journal.

## Run
Open `C:\Users\Jeremy\Scripts\Music-Super-DeDuper` and start `run-super-deduper-2a.bat` (console)
or `run-super-deduper-browser.bat` (browser). Both launchers switch to the project's `app` folder
automatically. To run Python directly, use `python -m shamusicclean` from that `app` folder.

Choose Remove Samples, review and confirm the selection, and check the sample report. Then choose
Process Music or Dedupe Collection and confirm its separate preview.

## Tests
In PowerShell, from the project folder:

```powershell
$env:PYTHONPATH='.\app;.\tests'
python -m unittest discover -s .\tests
```

To run the 50 named sample, duplicate and folder cases:
`$env:PYTHONPATH='.\app;.\tests'; python -m unittest -v test_rules_50`

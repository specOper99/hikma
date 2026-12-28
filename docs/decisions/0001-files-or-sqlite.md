# 1. Plain files, written safely, instead of a database

Date: 2026-12-28. Status: accepted for 0.7; to be looked at again when the triggers below are met.

## The question

Hikma runs on home machines that lose power without warning. It keeps about twenty small JSON files and two logs
under its data folder. Until 0.7, about half of them were rewritten in place, so a cut at the wrong moment left an
empty or half-written file. Python's standard library has SQLite, which is built for this. Should Hikma move to it?

## What was decided

Keep plain files. Write all of them through `hikma/store.py`: a second file, `fsync`, a rename, `fsync` of the folder.
The version before is kept and used when a file turns out to be damaged. Logs are appended line by line, each on the
disk before Hikma goes on.

## Why

- **The goal is met without a database.** 1,000 kills in the middle of writes leave no damaged file (`tests/test_store.py`),
  and a file damaged on purpose is replaced by the version before it.
- **The files are small.** The largest is a few hundred kilobytes and is written once a minute or less.
- **People open these files.** They can be read, copied, compared and repaired with any editor, and a backup is a copy.
- **Moving has a price.** Every user's data would have to be converted, with a way back for those who return to an
  older version.

## What would change this

- A store has to grow past about 5 MB, or be searched rather than read whole (the activity log and the ledger of jobs
  are the first candidates).
- Two processes must change the same file at the same time and lose nothing. Today the dashboard and the command line
  only share small files, and the last write wins.

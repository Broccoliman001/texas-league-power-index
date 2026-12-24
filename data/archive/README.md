# Season archive

2026 is frozen at commit `308d4c8e50fdda11a67c045b8a29c42045ce5124` (branch `archive/2026`).
The original 219 daily JSON snapshots (25,561,450 bytes uncompressed) remain intact in Git. The live checkout no longer needs duplicate copies of these files. This reduces checkout/Pages payload size, not the historical Git object database.

- Final standings: `data/archive/2026/standings.json` (minified, semantically identical to the source).
- Manifest: `data/archive/2026/manifest.json` (original paths, blob SHA and size for every snapshot).
- Website: `?season=2026` uses the archive; the root uses live standings. No history payload is loaded by default.
- 2026 contains regular-season standings and qualification data, not the championship results. Historic ratings use different model versions.

## Recover a lossless ZIP

From a Git clone with the original commit available:

```sh
git fetch origin archive/2026
git archive --format=zip --output=2026-original-snapshots.zip 308d4c8e50fdda11a67c045b8a29c42045ce5124 data/history data/standings.json
```

The archive branch is a preservation ref: do not update it. The exact commit is also an ancestor of main after merging this change. A full local ZIP can be kept as an independent backup.

## Rollover

The updater skips a completed archived season and only selects a new season with actual wins/losses and ten teams. It discards prior-season smoothing and comparison state. The active page remains on the last season until new standings are available. The daily workflow now builds future archives automatically from committed source files, verifies the source bytes and compact JSON, and refreshes the small season catalog. It archives only on or after October 1, with a completed forecast, no validation warnings, ten teams across all four views, and at least 120 games per team. Shortened or incomplete seasons require review. Rollover is blocked if the previous season is unarchived. The archive and snapshot removals are committed together. Never rewrite main history without preserving the referenced source commits.

# Brand marks

Each `<id>.svg` here is a third-party logo, stored as a canonical, paths-only SVG so it can
be compiled to data and drawn by the dashboard, the report, the desktop window and the web.
`PROVENANCE.json` records, for every file, where it came from, its size and SHA-256 before
and after canonicalisation, and the owner's recorded approval. `THIRD-PARTY-NOTICES.md` holds
the pack licences and the trademark and counsel caveats. `docs/branding/logo-assets.md` is
generated from the record.

To add or replace a mark:

1. Put the downloaded file in a scratch folder and write a manifest (see the header of
   `cli/scripts/brand-intake.js`) with the pack facts and the owner's words.
2. `node scripts/brand-intake.js --manifest <manifest.json>`. It refuses without the owner's
   words and refuses any SVG that is not plain filled paths (no script, style, image, use, mask,
   clip path, gradient, filter, id, group, external reference or data URI).
3. Point the entity's `mark` in `../registry.json` at the new id.
4. `node scripts/sync-brand.js`, then commit the source and the generated files together.

Never hand-edit a file in this folder: its hash is checked against `PROVENANCE.json`.

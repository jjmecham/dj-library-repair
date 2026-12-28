Create a music library duplicate detection tool.

The goal is to identify duplicate songs even when filenames, tags, artwork, and file sizes differ.

Search recursively through all subfolders.

Supported audio formats:
- MP3
- FLAC
- M4A
- AAC
- WAV
- AIFF

Use the following duplicate matching criteria:

1. Same file extension/type.
2. Length within 1 second.
3. Bitrate within 1 kbps.
4. Generate audio sample hashes from the actual audio stream, not the file contents or metadata.
5. Create hashes from at least three positions:
   - 10% into the track
   - 50% into the track
   - 90% into the track
6. If all three audio hashes match and duration matches, classify the files as audio duplicates regardless of:
   - Filename
   - Tags
   - Embedded artwork
   - File size
   - Folder location

When duplicates are found, select the best version using these rules in order:

1. Highest audio quality/bitrate.
2. Most complete metadata tags.
3. Embedded artwork present.
4. Largest file size (only when audio quality is equal).
5. If still tied, keep the oldest file and mark the others as duplicates.

After confirmation, delete duplicate losers and replace older collection
winners when the incoming match is better. These actions cannot be undone.

Generate a report containing:
- Original file path
- Duplicate file path(s)
- Duration
- Bitrate
- Metadata completeness score
- Artwork present (Yes/No)
- Recommended file to keep
- Reason for recommendation
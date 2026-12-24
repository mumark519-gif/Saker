# Files you attach to a message

When someone attaches files and asks about them, Saker reads them the way a person would: the whole file, not a
few search hits.

## What the agent gets

- **The contents travel with the message** they were attached to (`app/services/attachments.py`,
  `message_content`). The person's words come first, then one `<attachments>` block with each file:
  - PDF page by page (`[Page 4]`), Word with headings and tables in order, Excel sheet by sheet as CSV with the
    values cells show (`[Sheet: Q3, 120 rows]`), PowerPoint slide by slide with speaker notes, CSV/TSV as the table
    itself (first 2,000 rows), text, JSON, HTML and code as they are.
  - Up to 60,000 characters per message inline. A longer file sends its first part (about 30,000 characters) and
    tells the agent to read the rest with `read_attachment` (name, part). `search_attachments` still finds passages
    in very long files.
- **Photos are shown as pictures** (up to 5 per message, longest side 1,568 px, JPEG), not only described.
- **Scanned PDFs** (no text layer) are accepted; the agent reads their pages with `look_at_image`.
- **Every attached file is on the cloud computer** in `/home/user/input/` (before, only photos and videos were), so
  spreadsheets can be analysed and documents edited with `run_python`. `look_at_image` copies the file it needs, so
  an attached scan or photo can be looked at before any code ran.
- Files added in a reply go with that reply only. Editing a message keeps its files. Another person's file ids are
  ignored. The words alone are what Auto reads to pick a model (`attachments.own_text`).

## What people see

- The picker accepts PDF, Word, Excel, PowerPoint, CSV/TSV, text, Markdown, JSON, HTML, code, photos, videos and
  audio (`frontend/src/work/fileTypes.ts`; a test keeps it in step with the server's list).
- A file Saker can't open says why on its chip right away ("Save it as .xlsx and attach it again").
- A sent message shows the files that went with it, with an icon for each kind.
- Photos attach even without a vision model on the server: the description used for search is now best-effort.

## Still to do

- The same reading for files attached in Saker Code's message bar.
- PDF charts and diagrams: pages with pictures could be sent as page images to models that read PDFs visually.

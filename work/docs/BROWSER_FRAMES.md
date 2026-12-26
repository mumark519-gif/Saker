# Embedded parts of a page (iframes) in Saker's browser

Many things people ask Saker to do on the web happen inside an embedded part of a page that comes from another
site: a restaurant's booking calendar, an embedded sign-up or contact form, a store's payment box, a comment widget,
a classic rich-text editor, and many cookie notices. Saker's browser (`app/services/agent_browser.py`) reads and
uses these like the rest of the page.

## What the agent sees

- **Things you can use** include each embedded part's buttons, fields and lists. Their refs start with the part's
  number (`[f1e3]`) and the line says where they come from: `[f1e2] button[submit] "Confirm booking" (inside
  embedded opentable.com)`. They work with every action (click, type, select, hover, upload, batch), in `find`,
  and in `ask_person_to_type`.
- **The text** of each embedded part follows the page text, under `Inside the embedded part from <site>` (up to
  2,500 characters each, at most four parts; `find` and `page_text` search and read all of it). It's marked as
  information from the website, and checked for prompt injection like the page itself.
- **Cookie notices in a frame** (Sourcepoint, OneTrust, TrustArc, Didomi, Usercentrics, or a frame inside a dialog)
  are listed under "A pop-up is open", so Saker closes them first, as it does for notices in the page.

## What's left out

- Hidden or tiny frames (under 40×20 pixels), frames that have gone away, and adverts (DoubleClick, AdSense,
  Amazon ads, Taboola, Outbrain and similar). At most six embedded parts and 150 things in each are listed.

## Safety

- A click **by position** (x and y) that lands inside an embedded part is looked up inside that part, nested frames
  included. A "Pay", "Confirm booking" or "Send" button there waits for the person's OK, the same as anywhere else;
  if Saker can't tell what is under the spot, it asks.
- Card numbers, passwords and codes inside a payment frame are refused for typing, and the person types them into
  Saker's secure box (`ask_person_to_type`), which fills the field inside the frame. The values never reach the model.
- Every request an embedded part makes goes through the same public-address check as the page.

## Tests

`tests/test_browser_frames.py`, against a real Chromium with the embedded parts served from another site:
a booking widget read, filled, approved and confirmed; a payment frame typed by the person; a cookie notice in a
frame pointed out and closed; adverts left out; a click by position on a frame's button still needing the OK.

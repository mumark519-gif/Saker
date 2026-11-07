# Falcon Work Context extension

Manifest V3 Chrome/Edge popup. Load this directory as an unpacked extension to test it. It requests only temporary `activeTab` access when invoked and asks for access to the configured Falcon API host at setup. The access token is stored in `chrome.storage.session` (memory-only); the API origin is stored separately and contains no secret.

Sign in to the same Falcon account (including MFA), choose a Hub, capture the active page title/URL/selected text, review it, and explicitly create a **pending** canonical Work Run. URL query and fragment are omitted. It does not start the Run, control the page, or silently transmit full page contents. Page text is labeled untrusted in the Run goal. Sign-out calls Falcon's server-side revocation endpoint when connected; changing API origin clears the extension token.

Run `npm test` and `npm run check` for the local contract checks. Chrome/Edge installation, browser acceptance, signed store submission, extension-to-Run live acceptance and richer authorized page actions remain unverified.

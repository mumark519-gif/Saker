# Chrome Web Store listing

Everything to paste into the developer dashboard (https://chrome.google.com/webstore/devconsole).
Upload: `saker-chrome.zip` from `npm run zip`. Public page: https://chromewebstore.google.com/detail/saker-for-chrome/gfdbjblacfkgmodfknkgecoldkeepibl

## Store listing tab

**Name:** Saker for Chrome (from the manifest)

**Summary (from the manifest, max 132 characters):**
Saker in a side panel: it does tasks on the page you're on or across your tabs, in your own Chrome. Save and schedule shortcuts.

**Category:** Productivity → Workflow & planning

**Language:** English

**Description:**

Saker is an AI helper that does the work for you, right in your own Chrome.

Open the side panel, say what you need, and watch Saker do it step by step on the page you're on or across your tabs. A soft green glow and a "Saker is working" bar show you which page it's using, with Stop always one click away.

• Compare products, prices and reviews across shopping sites
• Summarize articles, papers and long threads in a few bullet points
• Fill in forms and applications from your details
• Research a topic across many pages and bring back one clear answer with sources
• Pull tables and lists out of web pages

It's a real conversation: answers come with sources, tables and lists, and you can ask a follow-up right in the side panel. Recent chats are one click away.

You stay in charge. Saker shows every step as it works, and it asks for your OK, right in the side panel, before it submits a form, sends or posts a message, deletes something or buys anything. It never types passwords or card numbers.

Save the tasks you repeat as shortcuts, type / to run them, or put them on a schedule: a morning news brief on weekdays, a daily price check, a weekly to-do list.

Saker for Chrome works with your Saker account. The same account works on the web (work.saker.llc), on the desktop app and on Android, so a task you start in Chrome is there everywhere.

Free to start. Paid plans add more usage.

**Graphic assets:**
- Store icon 128×128: `icons/icon-128.png`
- Screenshots 1280×800: `store/screenshot-1.png` to `store/screenshot-4.png`
- Small promo tile 440×280: `store/promo-tile-440x280.png`

**Official URL:** https://saker.llc  **Support URL:** https://saker.llc/contact

## Privacy practices tab

**Single purpose:**
Saker for Chrome lets you give an AI helper a task in the side panel and have it carry out that task on web pages in your browser, with your approval before anything is submitted or sent.

**Permission justifications:**
- `sidePanel`: Saker's chat and task list live in the Chrome side panel.
- `tabs`: to see which tab you're on, open the pages a task needs and switch between them.
- `tabGroups`: keeps the tabs a task opens together in one labeled group, so you can see and close them.
- `scripting`: to read the page and click, type and scroll on it while a task you started is running.
- `storage`: saves your sign-in, shortcuts and preferences in Chrome.
- `alarms`: runs the shortcuts you scheduled at the times you chose.
- `notifications`: tells you when a task is done or needs your OK.
- `contextMenus`: adds "Ask Saker about this page" to the right-click menu.
- Host permission `<all_urls>`: the person decides which websites a task needs, so Saker must be able to open and read any site they ask it to work on. It acts only on tabs used by a task the person started.

**Remote code:** No, I am not using remote code. (All JavaScript is in the package.)

**Data usage (tick these):**
- Personally identifiable information: yes (account email, used for sign-in)
- Authentication information: yes (the sign-in token for the person's own Saker account)
- Website content: yes (text, layout and screenshots of pages used by a task, only while a task runs)
- User activity: yes (the clicks and typing Saker does during a task, shown back to the person as steps)
- Personal communications: yes (a task can read a message page, such as email, when the person asks for it)
- Web history: yes (the address and title of the tabs the person shares with a task, never Chrome's history)
- Leave unticked: health, financial and payment, location.

**Certify all three:** not sold to third parties; not used for purposes unrelated to the single purpose; not used for creditworthiness or lending.

**Privacy policy URL:** https://saker.llc/privacy (has a "Saker for Chrome" section)

## Distribution tab

Public, all regions. Free (payments happen on saker.llc, not in the store).

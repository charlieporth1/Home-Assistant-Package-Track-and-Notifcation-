# AI Changelog

Changes made to this project with AI assistance (Claude Code).

## 2.0.0 (2026-12-18): 17TRACK only, renamed to Package Tracker

**Request:** "remove any shopify reference or code, it should only work with 17track".

- **Removed:**
  - Sign in with Shop (OAuth and application credentials).
  - The email (IMAP) reader and its parser.
  - Reading Shop app notifications from Android phones.
  - The *Shop account* sensor.
  - Store, item and order fields.
- **Renamed:**
  - Domain `shop_packages` → `package_tracker` (*Package Tracker*).
  - Card `custom:package-tracker-card`, panel URL `/package-tracker`.
  - Events `package_tracker_package_updated` and `package_tracker_announcement`.
  - Entity IDs now start with `package_tracker_`.
- **17TRACK is the source of truth:**
  - Each check lists every number in the API account (`gettracklist`, all pages). It then fetches details (`gettrackinfo`, in batches of 40) for packages still moving or new.
  - A number deleted in 17TRACK leaves the list.
  - A package's name is its 17TRACK *tag*.
- **Statuses follow 17TRACK:**
  - not found, label created, in transit, ready for pickup, out for delivery, delivered, problem.
  - New sensors: *Ready for pickup* and *Waiting for carrier*. *Not shipped yet* was removed.
- **Setup and actions:**
  - Setup asks only for the 17TRACK key and checks it. The entry's unique ID is a hash of the key.
  - Options: *17TRACK and polling* (a new key, check interval, days to show delivered packages), and *Announcements and notifications*.
  - Actions: `add_package` (registers with 17TRACK, with a name), `rename_package` (changes the tag), and `remove_package` (deletes from 17TRACK). `update_package` was removed.
- **Announcements:**
  - The first sync is silent.
  - The 6-hour window now uses the carrier's event time.
  - Packages without a name are "a UPS package" or "a package".
  - Phone notifications open the package on 17TRACK.
- **Other changes:**
  - The icon is recolored teal.
  - `deploy.sh` backs up and removes the old `shop_packages` integration and its YAML package.
  - Tests were rewritten against a fake 17TRACK account, plus HTTP tests of the v2.2 client: 19 pass.

## 1.0.0 (2026-12-18): Shop Packages integration, panel, card and announcements

**Request:** Make a custom Home Assistant dashboard in this directory that brings Shopify's Shop app package tracking into Home Assistant. The user signs in so it is tied to their account. It is exposed to Google Home so Google speakers announce package deliveries with the package name, and it can also announce locally, like Alexa's Amazon delivery announcements. It needs a dashboard and a card, works on phones, and has a `README.md` and `AI-Changelog.md`. Deploy it on max-ubuntu-server to test. Added while building: let the user turn on Home Assistant package notifications.

- **Research and the decision on sources:**
  - Shop has no public API for orders or deliveries. **Sign in with Shop** (OpenID Connect at `accounts.shop.app`, PKCE required) only returns the user's name and email.
  - The user chose these sources instead: email (IMAP), the Shop app's Android notifications through the Companion app, and 17TRACK for carrier status. Packages can also be added by hand.
- **Integration (`custom_components/shop_packages`):**
  - Config flow with a menu: *Sign in with Shop* (OAuth with PKCE through application credentials) or *Set up without signing in*.
  - Then two steps: *Package sources* (checks the IMAP login and the 17TRACK key) and *Announcements and notifications*. Both can be changed under **Configure**.
  - Email reader: fetches subjects first and only downloads order and shipping emails. It recognises Shopify store emails and UPS, USPS, FedEx, DHL, Amazon, OnTrac and Canada Post tracking numbers.
  - Package book: merges news by tracking number, then by order and store. Status only moves forward. Delivered packages are dropped after a set number of days.
  - Entities: package counts by status, *Last announcement*, *Shop account*, *Announcement pending*, the *Package announcements* and *Package notifications* switches, and *Package update*, *Play held announcements* and *Check now* buttons.
  - Actions: `refresh`, `announce_summary`, `announce_pending`, `clear_pending`, `test_announcement`, `add_package`, `update_package` and `remove_package`. Every status change fires the event `shop_packages_package_updated`.
- **Announcements (like Alexa):**
  - Spoken with `tts.speak` on Google Cast speakers (Google Home and Nest) or any media player, and with `assist_satellite.announce` on Home Assistant voice devices. For speech that stays local, use Piper.
  - Example: "Your delivery has arrived. Wool Runners from Allbirds was delivered." Item names can be turned off so gifts are not given away.
  - Quiet hours hold news back, the *Announcement pending* sensor turns on (like Alexa's yellow ring), and the held news plays when quiet hours end.
  - Only news from the last 6 hours is spoken, so the first email check does not read out old mail.
  - Google Home: the YAML package adds the scripts *Package update* and *Package news* ("Hey Google, activate Package update"). An option exposes the buttons and switches to Home Assistant Cloud.
- **Phone notifications (added on request):**
  - Choose `notify.mobile_app_*` (or any notify action) and the statuses that send one. Defaults: out for delivery, delivered, problem.
  - Tapping a notification opens the carrier's tracking page. A newer push about the same package replaces the older one. They are not held during quiet hours.
  - Switch: *Package notifications*. It is also in the panel's *Announcements* box.
- **Dashboard:**
  - **Packages** sidebar panel: package list, *Add a package*, announcement controls with on/off buttons, and a status for each source.
  - `custom:shop-packages-card`, loaded by the integration itself, with a visual editor. It shows progress, tracking links and the expected delivery date. It only redraws when its own sensor changes, so it does not slow the tab down.
  - `dashboards/shop-packages.yaml`: a *Packages* view and a one-column *Phone* view.
  - Mobile: one column below 870px, 44px touch targets, 16px inputs (stops iOS zooming in), safe-area padding. The card switches to its compact layout by its own width.
- **Icon:** `icon.png`, `images/icon.png` and `custom_components/shop_packages/brand/` (a package with sound waves on Shop purple).
- **Deployment (`scripts/deploy.sh`):**
  - Backs up the old version, installs the integration and the YAML package, runs `check_config`, and restores the old version if Shop Packages caused an error. Then it restarts the container.
  - With `HA_SSH_PASSWORD`, it logs in through OpenSSH's askpass. The password stays in the environment and is never written to disk. `sshpass` was dropped because it fails when ssh's input is a pipe.
- **Testing:**
  - 19 tests pass on Home Assistant 2026.10.4 (pytest-homeassistant-custom-component). They cover the email, notification and 17TRACK parsers, merging, the config flow without sign-in, adding and updating packages, the summary spoken on the chosen speaker, Shop notifications being announced, quiet hours holding news back, both switches, phone notifications, and the panel and card files being served.
  - Fixed from the tests: number fields with no unit were rejected by Home Assistant.
  - Deployed to max-ubuntu-server (Home Assistant 2026.12.0) on 2026-12-18. The configuration check passed, Home Assistant restarted with no errors, and the integration loaded. It has not been added under Devices & services there yet, because that needs the user's email app password and speaker choices.
  - Not tested: Sign in with Shop with a real client ID (none was available), and a real Google Home speaker. No test announcement was played on the house speakers without asking.

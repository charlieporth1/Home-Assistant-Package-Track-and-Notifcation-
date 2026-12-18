<p align="center"><img src="images/icon.png" width="120" alt="Package Tracker icon"></p>

# Package Tracker for Home Assistant

Package Tracker follows your parcels with [17TRACK](https://www.17track.net/). It speaks deliveries on your speakers the way Alexa announces Amazon deliveries, and sends Home Assistant notifications to your phones.

- **Your packages** are the tracking numbers in your 17TRACK API account. Add them in the Home Assistant panel or with an action, and give each one a name such as *New headphones*. 17TRACK works out the carrier; it supports more than 3,000.
- **Spoken announcements:**
  - Example: *"Your delivery has arrived. New headphones was delivered."*
  - Plays on Google Home and Nest speakers (through Google Cast), on any other media player, and on Home Assistant voice devices.
  - Quiet hours hold news back until morning, and a *pending* light shows that news is waiting.
- **Phone notifications:** push to the Companion app, or to any `notify` action, for the statuses you choose. Tapping one opens the package on 17TRACK.
- **Google Home:** say "Hey Google, activate Package update" to hear what is arriving.
- **Dashboard:** a *Packages* sidebar panel, a Lovelace card and an optional YAML dashboard. All of them work on phones.

New here? Follow [Setup.md](Setup.md) step by step.

## What you need

A **17TRACK API key**:

1. Sign up at [api.17track.net](https://api.17track.net/).
2. Open *Settings → Security → Access key* and copy the key.

The free plan includes a quota of tracking numbers. Each number counts once, when it is registered. Checking its status again is free.

## Install

### HACS (custom repository)

1. In HACS, open the ⋮ menu, choose *Custom repositories*, add `https://github.com/charlieporth1/ha-shop-app` and set the type to *Integration*.
2. Install **Package Tracker**, then restart Home Assistant.

### By hand

Copy `custom_components/package_tracker` into the `custom_components` folder of your config folder, then restart.

### With the deploy script (Home Assistant in Docker on another machine)

```bash
HA_HOST=user@server HA_CONFIG_DIR=/path/to/ha-config ./scripts/deploy.sh
# Servers without an SSH key: also set HA_SSH_PASSWORD in the environment.
```

The script:

1. Backs up the installed version.
2. Copies the integration and `packages/package_tracker.yaml`.
3. Checks the configuration. If Package Tracker caused an error, it puts the old version back.
4. Restarts the container.

It also removes the 1.x integration, `shop_packages`, keeping a backup.

## Set up

**Settings → Devices & services → Add integration → Package Tracker**

1. **17TRACK API key.** The key is checked before it is saved.
2. **Announcements and notifications:**
   - **Text-to-speech engine:** for speech that stays local, use **Piper** (the Wyoming add-on or container). Google Translate and Home Assistant Cloud voices go through the internet.
   - **Speakers:** Google Home, Nest Audio, Nest Hub and speaker groups appear through the **Google Cast** integration. Any other `media_player` works too.
   - **Home Assistant voice devices:** `assist_satellite` entities (Voice PE, ESPHome satellites). These announce with `assist_satellite.announce`.
   - **Announce:** deliveries and problems (on by default), out for delivery or ready for pickup, and new shipments.
   - **Say package names:** works like Alexa's setting. Turn it off so a gift is not given away; packages are then called "a UPS package".
   - **Quiet hours:** to turn them off, set the start and end to the same time.
   - **Volume:** 0 leaves the speaker volume as it is.
   - **Send phone notifications to:** pick `notify.mobile_app_<phone>` for each phone (the Companion app adds these), or any other notify action. Leave it empty for no notifications.
   - **Notify when a package is:** by default, out for delivery, ready for pickup, delivered, or having a problem. *Shipped* can be added. Phones are notified at any hour, and their own do-not-disturb applies. Quiet hours hold back only the spoken announcements.
   - **Also show a notification in Home Assistant:** adds a persistent notification under the sidebar's bell.

To change any of this later, open the integration and choose **Configure**:

- **17TRACK and polling:** a new key, how often to check (15 minutes by default), and how many days delivered packages stay on the list.
- **Announcements and notifications:** the settings from step 2.

### Adding packages

You can add a package in any of these ways:

- In the **Packages** panel, under *Add a package*: enter the tracking number and a name.
- With the action `package_tracker.add_package`.
- On the 17TRACK website or app, signed in to the same account as the API key. The name you give it there is its *tag*.

Package Tracker reads every number in the account on each check. A number deleted in 17TRACK also leaves Home Assistant.

## Google Home

**Speaking on Google Home speakers:** pick them under *Speakers*. Home Assistant casts the message to them directly over your network.

**Asking Google:** the YAML package `packages/package_tracker.yaml` adds two scripts:

| Script | Say |
|---|---|
| `script.package_update` | "Hey Google, activate **Package update**" |
| `script.package_held_announcements` | "Hey Google, activate **Package news**" |

How the scripts reach Google:

- **Manual `google_assistant:` integration:** scripts are exposed when `script` is in `exposed_domains`. Then say "Hey Google, sync my devices".
- **Home Assistant Cloud:** expose the scripts under *Settings → Voice assistants → Expose*, or turn on **Expose the announce buttons to Google Assistant** in the options.

You can also expose the *Package announcements* switch, then say "Hey Google, turn off package announcements".

Google does not tell Home Assistant which speaker heard the question, so the answer plays on the speakers chosen in the options. To answer on one speaker, copy the script and pass `media_player:`.

The packages folder must be loaded in `configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

## Dashboard

### Packages panel

The panel is in the sidebar. It shows:

- Every package with its progress, location, expected date and a link to 17TRACK.
- *Add a package*.
- *Announcements*: the on/off buttons, Package update, a test message and held news.
- *17TRACK*: whether the last check worked.

On a phone the panel becomes one column with large buttons.

### Card

```yaml
type: custom:package-tracker-card
title: Deliveries          # optional
entity: sensor.package_tracker_packages   # optional, found by itself
show_delivered: true
show_actions: true         # announce and refresh buttons
max_items: 10
```

The integration loads the card, so you don't need to add a resource. The card has a visual editor.

### YAML dashboard

`dashboards/package-tracker.yaml` has a *Packages* view and a one-column *Phone* view. To register it:

```yaml
lovelace:
  dashboards:
    package-tracker-yaml:
      mode: yaml
      filename: dashboards/package-tracker.yaml
      title: Packages (YAML)
      icon: mdi:package-variant-closed
```

## Entities

| Entity | What it shows |
|---|---|
| `sensor.package_tracker_packages` | Packages not yet delivered. The attribute `packages` lists every package shown: id, tracking number, name, carrier, status, location, ETA and last event. |
| `sensor.package_tracker_on_the_way`, `…_out_for_delivery`, `…_ready_for_pickup`, `…_waiting_for_carrier`, `…_delivery_problems`, `…_delivered_today` | Counts. The attribute `items` names the packages. |
| `sensor.package_tracker_last_announcement` | What was said last |
| `binary_sensor.package_tracker_announcement_pending` | On while news is held for after quiet hours |
| `switch.package_tracker_package_announcements` | Turns spoken announcements on or off |
| `switch.package_tracker_package_notifications` | Turns phone notifications on or off |
| `button.package_tracker_package_update`, `…_play_held_announcements`, `…_check_now` | Speak the summary, play held news, check now |

Each status is one of 17TRACK's main statuses:

| Package Tracker | 17TRACK |
|---|---|
| `not_found` | NotFound |
| `info_received` | InfoReceived |
| `in_transit` | InTransit |
| `available_for_pickup` | AvailableForPickup |
| `out_for_delivery` | OutForDelivery |
| `delivered` | Delivered |
| `exception` | DeliveryFailure, Exception, Expired |

## Actions

| Action | What it does |
|---|---|
| `package_tracker.add_package` | Registers `tracking_number` with 17TRACK. `name` is optional and spoken in announcements. `carrier` takes a 17TRACK carrier code, only needed when the carrier is detected wrong. Returns `package_id`. |
| `package_tracker.rename_package` | Changes the name of `package` (a tracking number or id). Also changes the tag in 17TRACK. |
| `package_tracker.remove_package` | Deletes `package`, or every delivered package with `all_delivered: true`, from the 17TRACK account |
| `package_tracker.announce_summary` | Speaks the summary. Pass `media_player` to speak somewhere else. Returns the text. |
| `package_tracker.announce_pending` / `clear_pending` | Plays or forgets held news |
| `package_tracker.test_announcement` | Speaks `message` |
| `package_tracker.refresh` | Asks 17TRACK now |

## Events and automation ideas

Every status change fires `package_tracker_package_updated`, with `old_status`, `new_status` and the package fields. Every announcement fires `package_tracker_announcement`.

Light a lamp while news is waiting, like Alexa's ring:

```yaml
automation:
  - alias: Package news light
    triggers:
      - trigger: state
        entity_id: binary_sensor.package_tracker_announcement_pending
    actions:
      - action: "light.turn_{{ 'on' if trigger.to_state.state == 'on' else 'off' }}"
        target: { entity_id: light.hallway }
        data: "{{ {'color_name': 'yellow'} if trigger.to_state.state == 'on' else {} }}"
```

Phone notifications are built in (see *Set up*). For a custom push, for example to one person only, use the event:

```yaml
  - alias: Package delivered push (custom)
    triggers:
      - trigger: event
        event_type: package_tracker_package_updated
        event_data: { new_status: delivered }
    actions:
      - action: notify.mobile_app_pixel_10_pro_xl
        data:
          title: Package delivered
          message: "{{ trigger.event.data.name or 'A package' }} was delivered"
```

## How announcements decide what to say

- The first check after setup fills the list without speaking.
- Only carrier news from the last 6 hours is spoken, so a check after a long outage does not read out old news.
- If one package moved several steps at once, only its latest step is said.
- Examples:
  - *"Your delivery has arrived. New headphones was delivered."*
  - *"A FedEx package is out for delivery and should arrive today."*
  - *"Lamp is ready for pickup."*
  - Summary: *"One package out for delivery today: New headphones. Two packages on the way."*

## Privacy

Your tracking numbers and package names go to 17TRACK. Speech can stay on your network if you use Piper with Cast speakers or voice devices. Phone notifications travel through Google's or Apple's push service, as all phone pushes do; the Companion app's *local push* setting avoids that on your home Wi-Fi.

## Limits

- 17TRACK updates a number on its own schedule, usually every few hours. Checking more often than every 15 minutes rarely brings news sooner.
- The integration uses 17TRACK API v2.2. 17TRACK calls this version legacy but still serves it.

## Development

```bash
python3.14 -m venv .venv && .venv/bin/pip install pytest-homeassistant-custom-component
.venv/bin/pytest
```

See [AI-Changelog.md](AI-Changelog.md) for the change history.

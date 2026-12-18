# Setting up Package Tracker

Follow these steps in order. Each one takes a few minutes. See [README.md](README.md) for everything Package Tracker can do.

## What you need

- Home Assistant 2025.6 or newer.
- A free 17TRACK API account (step 1).
- For spoken announcements:
  - Speakers: Google Home or Nest speakers added through the **Google Cast** integration, or any other media player, or a Home Assistant voice device.
  - A text-to-speech engine, such as **Piper** (stays on your network) or Google Translate.
- For phone notifications: the **Home Assistant Companion app** on each phone, signed in to your Home Assistant.

## 1. Get a 17TRACK API key

1. Go to [api.17track.net](https://api.17track.net/) and create an account.
2. Open **Settings → Security → Access key**.
3. Copy the key. You'll paste it in step 4.

The free plan includes a set number of tracking numbers. A number uses up quota once, when it is added. Checking it again is free.

## 2. Install the integration

Choose one of these ways.

### With HACS

1. Open **HACS**, then the **⋮** menu (top right), then **Custom repositories**.
2. Add `https://github.com/charlieporth1/ha-shop-app` with the type **Integration**.
3. Search for **Package Tracker** and click **Download**.
4. Restart Home Assistant: **Settings → System → ⏻ → Restart Home Assistant**.

### By hand

1. Copy the folder `custom_components/package_tracker` from this repository into `custom_components` in your Home Assistant config folder. Create `custom_components` if it does not exist.
2. Restart Home Assistant.

### With the deploy script (Home Assistant in Docker on another computer)

From this repository on your computer:

```bash
HA_HOST=user@server HA_CONFIG_DIR=/path/to/ha-config ./scripts/deploy.sh
```

- If the server has no SSH key for you, add `HA_SSH_PASSWORD=...` before the command. The password stays in the environment and is never saved to a file.
- To avoid typing these values each time, put `HA_HOST` and `HA_CONFIG_DIR` in `scripts/deploy.local`. Git ignores that file.
- If the Docker container is not named `home-assistant`, also set `HA_CONTAINER`.

The script:

- Backs up any installed version, including the old *Shop Packages* 1.x.
- Copies the new files.
- Checks the configuration and puts the old version back if anything is wrong.
- Restarts Home Assistant.

## 3. Turn on the voice scripts (optional, for Google Assistant)

The file `packages/package_tracker.yaml` adds the scripts *Package update* and *Package news*, which you can start by voice.

1. Make sure `configuration.yaml` loads the packages folder:

   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```

2. Copy `packages/package_tracker.yaml` into the `packages` folder of your config folder. The deploy script already does this.
3. Restart Home Assistant.

## 4. Add Package Tracker

1. Go to **Settings → Devices & services → Add integration**, and search for **Package Tracker**.
2. Paste your **17TRACK API key** and click **Submit**. If 17TRACK refuses the key, you see the error right away.
3. On the next screen, choose how you hear about deliveries:

| Setting | What to pick |
|---|---|
| Text-to-speech engine | **Piper** keeps speech on your network. Google Translate also works. |
| Speakers | Your Google Home or Nest speakers, or a speaker group |
| Voice devices | Home Assistant Voice or ESPHome satellites, if you have any |
| Announce | Deliveries and problems (on by default), out for delivery and ready for pickup, new shipments |
| Say package names | Turn this off if names could spoil a gift. Packages are then called "a UPS package". |
| Quiet hours | When speakers stay silent. News waits until the end of quiet hours. |
| Volume | 0 leaves the speaker volume as it is |
| Send phone notifications to | `notify.mobile_app_<your phone>` for each phone |
| Notify when a package is | By default: out for delivery, ready for pickup, delivered, or a problem |

4. Click **Submit**. A **Packages** item appears in the sidebar.

To change these settings later, open **Settings → Devices & services → Package Tracker → Configure**.

## 5. Add your packages

Use any of these:

- **Packages panel** (sidebar): under **Add a package**, enter the tracking number and a name such as *New headphones*, then click **Add**.
- **The 17TRACK website or app**: sign in to the same account as your API key. The *tag* you give a number there becomes its name.
- **An action** (in an automation or **Developer tools → Actions**):

  ```yaml
  action: package_tracker.add_package
  data:
    tracking_number: 1Z999AA10123456784
    name: New headphones
  ```

17TRACK detects the carrier by itself. A new number may show **Waiting for carrier** for a few hours until the carrier has news.

## 6. Check that announcements work

1. In the **Packages** panel, open **Announcements** and click **Test**. Your speakers say a test sentence, or the text in **Say on speakers** if you typed any. It plays out loud, so warn anyone nearby.
2. Click **Package update** to hear a summary of your packages.

No sound? Check these:

- The speakers are on and appear under **Settings → Devices & services → Google Cast**.
- **Developer tools → Actions → `tts.speak`** works with the same engine and speaker.
- The *Package announcements* switch is on.
- You are not inside your quiet hours. During quiet hours, news is held, **Announcement pending** turns on, and **Play held** plays it.

## 7. Add the card to a dashboard (optional)

1. Edit a dashboard, click **Add card**, and search for **Package Tracker**.
2. To write the card in YAML instead:

   ```yaml
   type: custom:package-tracker-card
   title: Deliveries
   show_delivered: true
   show_actions: true
   ```

For a full dashboard with a phone view, add this to `configuration.yaml` and restart:

```yaml
lovelace:
  dashboards:
    package-tracker-yaml:
      mode: yaml
      filename: dashboards/package-tracker.yaml
      title: Packages (YAML)
      icon: mdi:package-variant-closed
```

Also copy `dashboards/package-tracker.yaml` into the `dashboards` folder of your config folder.

## 8. Ask Google about your packages (optional)

1. Expose the scripts to Google:
   - **Home Assistant Cloud:** go to **Settings → Voice assistants → Expose**, and expose *Package update* and *Package news*.
   - **Manual `google_assistant:` setup:** include `script` in `exposed_domains`.
2. Say **"Hey Google, sync my devices."**
3. Then say **"Hey Google, activate Package update."**

Google does not say which speaker heard you, so the answer plays on the speakers you chose in step 4.

## Upgrading from Shop Packages 1.x

1. Delete the old **Shop Packages** entry under **Settings → Devices & services**, if you added one.
2. Install Package Tracker (step 2). The deploy script removes the old files and keeps backups. If you install by hand or with HACS:
   - Delete `custom_components/shop_packages`.
   - Delete `packages/shop_packages.yaml`. Its scripts have the same names as the new ones, so Home Assistant reports an error while both files are there.
3. Update dashboards:
   - `custom:shop-packages-card` becomes `custom:package-tracker-card`.
   - Entity IDs now start with `package_tracker_`.
4. Update automations: the actions, and the events `package_tracker_package_updated` and `package_tracker_announcement`, now use the `package_tracker` names.

## Troubleshooting

| Problem | Fix |
|---|---|
| *Package Tracker* is not in the integration list | Restart Home Assistant after installing, then refresh the browser with Ctrl+Shift+R |
| "17TRACK refused this API key" | Copy the access key again from api.17track.net. It is the key itself, not your login. |
| "Cannot reach 17TRACK" | Home Assistant needs internet access to reach `api.17track.net` |
| The card says *Custom element doesn't exist* | Add the integration first (step 4); it loads the card. Then refresh the browser. |
| A package never updates | 17TRACK updates on its own schedule, usually every few hours. Click the ⟳ (**Check now**) button on the card, or press the **Check now** button entity, to fetch the latest. |
| The 17TRACK box in the panel shows an error | The key changed or the quota ran out. Enter a new key under **Configure → 17TRACK and polling**. |

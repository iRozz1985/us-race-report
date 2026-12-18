# US Race Report

A web page, rebuilt every day, listing today's US horse races from Sporting Life. For each race it shows the surface (turf or dirt), whether it is a quarter horse race, the number of runners, and columns for coupled entries and also-eligibles.

## How to read this report

- **Time**: as listed by Sporting Life, which is UK time.
- **Surface**: Turf or Dirt, taken from Sporting Life.
- **Quarter horse (QH)**: a race is marked QH if it is run over less than 4 furlongs (under 880 yards), or if "quarter" is in the race name. For example 1f 80y is QH, 4f 110y is not.
- **Runners**: number of declared runners (non-runners are not counted).
- **Coupled and Also eligible**: **Sporting Life does not supply coupled entries or also-eligibles.** A dash means "not in the source", not "none". The builder watches for them anyway. If the source ever starts providing them, they will appear in these columns, and the "Data notes" section at the bottom of the page will list any unusual values seen that day.

## Equibase paste-in page

Sporting Life has no coupled entries or also-eligibles, and Equibase blocks automated access, so `paste.html` reads an Equibase card that you copy yourself. It is linked from the top of the report.

1. Open the race card for the track and day on equibase.com in your browser.
2. Click on the card page, press **Ctrl+A** (select all), then **Ctrl+C** (copy).
3. Open `paste.html`, click in the big box and press **Ctrl+V**, then click **Read card**.

For each race it lists post time, race type, distance, surface (Turf/Dirt, or the surface as written for anything else), quarter horse, runners, coupled entries and also-eligibles. Runners does not count also-eligibles; they are listed separately under the table with program number and name. **Copy results** copies the table so it pastes into Excel. Everything runs in your browser and nothing is sent anywhere.

- **Quarter horse**: "(Quarter Horse)" on the card, or a distance under 4 furlongs (880 yards).
- **Also eligible**: runners listed after "Also Eligibles:" on the card.
- **Coupled**: checked on a real Oaklawn Park card. Coupled entries are read from the card's own "Coupled Entries" line and from letter-suffixed program numbers (1 and 1A), and shown like "1 Astro Beau / 1A Princeton". Two runners with the same program number are also flagged as a fallback. Post positions are not used, because on real cards they differ from program numbers. Rarer formats (for example a mutuel field "1X") have not been seen. A dash means none were found.
- **Missing header**: if the pasted text has no track name or date, the track is taken from the start of the race titles when it can be, otherwise the page says "Track name not in pasted text" and "date not in pasted text".

## Setting it up on GitHub

1. Sign in at github.com and click **New repository**. Give it a name (for example `us-race-report`), choose **Public**, and click **Create repository**.
2. On the new repository page click **uploading an existing file**. Drag in these files from this folder: `build_us_report.py`, `requirements.txt`, `.gitignore`, `README.md`, `index.html` and `paste.html`. Click **Commit changes**.
3. Create the workflow. The hidden `.github` folder is awkward to upload, so do it on the website: click **Add file > Create new file**. In the name box type exactly `.github/workflows/update-us-report.yml` (typing the slashes creates the folders). Open `.github/workflows/update-us-report.yml` from this folder in Notepad, copy everything, paste it into the big box, and click **Commit changes**.
4. Turn on the web page: go to **Settings > Pages**. Under **Build and deployment**, set **Source** to **Deploy from a branch**, choose branch **main** and folder **/ (root)**, and click **Save**.
5. Run the report once: go to the **Actions** tab. If asked, click to enable workflows. Click **Update US race report** in the left list, then **Run workflow > Run workflow**. Wait for the green tick (about a minute).
6. Find your page address: **Settings > Pages** shows "Your site is live at ..." (normally `https://YOUR-NAME.github.io/us-race-report/`). Bookmark it.

After that it updates itself every day at 06:30 UTC. You can also press **Run workflow** at any time. No passwords or keys are needed.

## Running it on your own computer (optional)

```
pip install -r requirements.txt
python build_us_report.py
python build_us_report.py --selftest
```

The first builds `index.html`. The second runs the built-in checks.

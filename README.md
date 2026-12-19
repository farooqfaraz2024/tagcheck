# tagcheck: test GA4 and Firebase tags from a HAR file or Android logcat

**Drop in a capture of a user journey, and tagcheck tells you which analytics tags fired, with which parameters, and whether they match your tracking plan.** It replaces the slow, manual part of analytics QA: reading `/g/collect` requests in Charles or Proxyman, one by one, and comparing them with a spec by eye.

**▶ [Try it in your browser](https://farooqfaraz2024.github.io/tagcheck/)**: click *Load demo files*. Nothing to install, and your files never leave the browser tab.
**📄 [Sample report](https://farooqfaraz2024.github.io/tagcheck/sample-report.html)**: what a developer receives.

![Test against plan: coverage of the planned events for an Android capture](docs/images/test-android.png)

---

## Why I built it

In most digital teams, tracking for a new journey follows the same cycle:

1. An analyst writes the tracking plan: events, parameters, allowed values.
2. A developer implements it on the website and in the app.
3. Someone tests it **by hand**: walks the journey with a proxy tool open, finds every analytics request, decodes it and ticks it off against the plan.

Step 3 is slow, easy to get wrong, and usually done only once, before go-live. After that, tags get **removed or broken by later releases** and nobody notices until a report looks wrong.

tagcheck automates step 3 and makes it cheap enough to repeat on every release, for staging **and** live.

## What it does

It has two modes:

| | **Show what fires** (no plan needed) | **Test against plan** |
|---|---|---|
| Answers | *What is this site or app sending?* | *Is it built as specified?* |
| You get | Tags detected (GA4 IDs, Firebase), every event with its parameters, types and example values, a timeline, and problems that need no plan to spot | Pass / fail verdict, coverage per planned event (**pass · fail · missing**), every finding, and a timeline with problems marked |
| Use it for | Auditing a live journey, exploring an undocumented one, drafting a plan | Sign-off before go-live, re-testing after fixes, catching **deleted tags** on live |

### Checks against the plan
| Rule in the plan | Catches, for example |
|---|---|
| `required: true` | `purchase` sent without `currency` |
| `type: number` / `string` / `integer` / `boolean` | `value` sent as text `"25"`, so revenue can't be summed |
| `allowed: [...]` | `payment_type=credit_card` when the plan says `card` |
| `pattern` (regular expression) | `item_id=rch-25` instead of `RCH-025` |
| `min` / `max` | a recharge value of `0` or `25000` |
| planned event never fired | a tag that was **never built, or removed by a later release** |
| event or parameter not in the plan | undocumented tracking added by a developer |

### Checks that need no plan
- **Double tagging:** an identical event fired twice within 2 seconds (doubles revenue).
- `debug_mode` left on in production.
- Event names cut off at GA4's 40-character limit.
- **Placeholder values:** `undefined`, `null`, `(not set)` or empty strings from a broken dataLayer.
- Revenue fields (`value`, `price`, `tax`, `shipping`) sent as text.
- More than one GA4 property receiving the same traffic.
- **Consent Mode** state decoded from `gcs` (e.g. `G110` → ad_storage granted, analytics_storage denied).

Site-wide parameters set in the GA4 configuration tag (sent with every event) are detected and shown once, so they don't bury the parameters each event actually carries.

## Inputs

| Capture | From | Notes |
|---|---|---|
| **HAR file** (web) | Chrome DevTools, Proxyman, Charles (export as HAR) | GA4 hits are found by path (`/g/collect`), so **server-side GTM on a custom domain** works too. Batched requests (several events in one POST) are split into separate events. |
| **Android logcat** (app) | `adb logcat` with Firebase verbose logging | Each Firebase event is logged as readable text, including nested `items`. Duplicate front-end/service lines are merged. |
| **Tracking plan** | YAML | The same format as my [tracking-plan-as-code](https://github.com/farooqfaraz2024/tracking-plan-as-code) project, so one plan drives both the documentation and the testing. |

Several captures can be tested in one run, for example the web HAR and the app logcat of the same journey.

## Two versions, one engine

| | Browser version (`docs/index.html`) | Python version (`tagcheck/`) |
|---|---|---|
| Runs | In any browser: double-click the file, or use the [hosted page](https://farooqfaraz2024.github.io/tagcheck/) | `python -m tagcheck.app`, a local upload page at `http://127.0.0.1:8765` |
| Install | **Nothing.** Works offline on locked-down corporate laptops. | Python 3.9+ and four packages |
| Extras | Several files at once, **download report**, **CSV export** | Readable, tested modules to build on |

Both give **identical findings** for the same files. The browser version is a direct JavaScript port of the Python modules.

## Privacy

HAR files can contain cookies, login tokens and personal data. So:
- **Headers and cookies are never read**, only the URL, the body and the timing of each request.
- URL parameters such as `token`, `session`, `password`, `otp` and `msisdn` are replaced with `[REDACTED]` as the file is loaded.
- Everything runs **locally**: in the browser tab, or in a temporary folder that is deleted as soon as the report is made.
- Values from captures are HTML-escaped in reports, and CSV cells are protected against spreadsheet formula injection.
- The repository contains **mock captures only** (a fictional `example-telecom.com`). Real captures are excluded by `.gitignore`.

## Quick start

**Browser version:** open the [hosted page](https://farooqfaraz2024.github.io/tagcheck/), or download `docs/index.html` and open it. Click **Load demo files**, then try both modes.

**Python version:**
```bash
git clone https://github.com/farooqfaraz2024/tagcheck.git
cd tagcheck
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m tagcheck.app            # then open http://127.0.0.1:8765
pytest -q                         # 12 tests
```

## Making a capture

**Web (HAR):** open Chrome in an Incognito window → DevTools (`Cmd+Option+I` / `F12`) → **Network** → tick **Preserve log** → walk the journey → **Export HAR (sanitized)**.
With Proxyman or Charles, export the session as **HTTP Archive (.har)**.

**Android app (logcat):** use a debug build, then:
```bash
adb shell setprop log.tag.FA VERBOSE
adb shell setprop log.tag.FA-SVC VERBOSE
adb logcat -v threadtime -s FA FA-SVC > recharge_android.log
```
Walk the journey, then stop with `Ctrl+C`.

> Since Android 7, release builds don't trust user-installed certificates, so proxy tools (Charles, Proxyman, mitmproxy) can't decrypt their traffic. Analytics QA is done on **debug builds**, and logcat avoids the proxy problem altogether.

## The tracking plan format

```yaml
journey: Prepaid recharge
owner: Self-care squad
events:
  purchase:
    description: Recharge payment succeeded.
    platforms: [android, ios, web]
    parameters:
      transaction_id: { type: string, required: true, pattern: "^T[0-9]{8}$" }
      value:          { type: number, required: true, min: 5, max: 1000 }
      currency:       { type: string, required: true, pattern: "^[A-Z]{3}$" }
      payment_type:   { type: string, allowed: [card, apple_pay, google_pay, wallet] }
```
The plan is checked when it loads: an unknown type, a broken pattern, or a name over GA4's limits is reported before any capture is tested. See [`plans/recharge.yaml`](plans/recharge.yaml) for the full demo plan.

## How it works

```mermaid
flowchart LR
    A[HAR file] --> B[har.py<br>read + redact]
    B --> C[ga4.py<br>decode /g/collect]
    D[logcat file] --> E[logcat.py<br>Firebase events]
    C --> F((Event))
    E --> F
    F --> G[inspector.py<br>what fires]
    F --> H[validate.py<br>vs plan.py]
    G --> I[HTML report]
    H --> I
```

GA4 web hits and Firebase app events are turned into the same `Event` shape, so every check works on both platforms.

```
tagcheck/
├── tagcheck/
│   ├── har.py          read HAR files, mask sensitive values
│   ├── ga4.py          decode GA4 /g/collect hits (single and batched, items, consent)
│   ├── logcat.py       read Firebase events from Android logcat
│   ├── capture.py      detect the file type
│   ├── events.py       the common Event shape
│   ├── plan.py         load and check the YAML plan
│   ├── validate.py     compare events with the plan
│   ├── inspector.py    "show what fires" summary and plan-free checks
│   ├── report.py       HTML reports (Jinja2 templates in templates/)
│   └── app.py          local upload page (Flask)
├── docs/index.html     browser version (also served on GitHub Pages)
├── plans/              tracking plans
├── samples/demo/       mock captures with planted bugs
├── tools/              demo capture generator
└── tests/              pytest
```

## Demo data

The demo captures come from a fictional telecom recharge journey, with bugs planted the way they usually appear in real builds:

| File | Result | Planted bugs |
|---|---|---|
| `recharge_web.har` | ✗ 2 errors, 1 warning | `value` sent as text, `payment_type` not an allowed value, `purchase` fired twice |
| `recharge_web_fixed.har` | ✓ passed | the same journey after the fixes |
| `recharge_android.log` | ✗ 3 errors, 1 warning | wrong `item_id` format, `add_payment_info` never fires, `purchase` missing `currency`, an unplanned `recharge_done` event |

`tools/make_demo_har.py` regenerates the web captures.

## Limitations

- **App events are read from logcat, not from network traffic.** Firebase sends events to `app-measurement.com` in an undocumented binary format, batched roughly hourly. The debug log is the reliable, readable source.
- In logcat, a text value `"25"` and the number `25` look the same, so type checks on app events are less strict than on web events.
- iOS (Xcode console) logs and other vendors (Meta, Google Ads, Adjust, AppsFlyer and others) are not read yet.

## Roadmap

- iOS Xcode console input
- Tag inventory for non-Google vendors
- Journey test cases: expected event **order**, e.g. `view_item → add_to_cart → purchase`
- Regression diff between two builds of the same journey
- Cross-checks such as `purchase.value` = sum of item `price × quantity`, and unique `transaction_id`

## Licence

MIT. See [LICENSE](LICENSE).

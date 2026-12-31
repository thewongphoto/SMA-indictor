# Crosspoints

Crosspoints is the app's name from 0.20.0. Android package/signing identity and
existing device storage are retained, so installing the matching signed APK
updates the existing app. The icon and SMA calculations are unchanged.
For the proposed website address, follow [the domain migration guide](docs/CROSSPOINTS_DOMAIN.md).

A private Python/Kivy app for US and Singapore stocks and ETFs. It finds the
SMA whose historical upward-crossing frequency is closest to a chosen target,
plots dividend/split-adjusted closes and compares three investment strategies.

| Platform | Current status |
| --- | --- |
| Android | Signed release APK distribution through GitHub Actions. Source version **0.22.0**. The branded startup hands off to Home or the first-open welcome as soon as the app renders. |
| Mac / desktop | Active Kivy app with real data and persistent local storage. |
| iPhone web | Version **0.22.0**. Local Python/saved data in Safari/Home Screen; Vercel + Supabase enables scheduled Web Push. Native releases remain paused. |

In 0.22.0, Backtest shows each strategy's ending value and return alongside
its dollar and percentage difference from buying at upward crossings.
See the [backtest review](docs/PLATFORM_RELEASES.md#android-and-iphone-web-0220).

Charts compares the target with the historical crossing rate and
marks unsaved lines with dashes. Home shows the price date, highlights cached
quotes and offers Undo after archiving. Alert labels explain the next setup step.
See the [phone review](docs/PLATFORM_RELEASES.md#android-and-iphone-web-0210).

A published tag requests a build. Check its result before installing.
Check the [Android workflow](https://github.com/thewongphoto/SMA-indictor/actions/workflows/android-debug.yml)
for a successful run and download its **sma-android-test** artifact.

## Start here

- [Install or update the Android APK](docs/ANDROID_APK_GUIDE.md).
- [APK signing, package security and Play Protect review](docs/ANDROID_PACKAGE_SECURITY.md).
- [Run on a Mac](START_HERE_MAC.md).
- [Deploy the iPhone web app through Vercel](docs/PRIVATE_IPHONE_INSTALLATION.md).
- [Release web-only fixes and review platform parity](docs/PLATFORM_RELEASES.md).
- [Enable optional release-update email signup](docs/EMAIL_SIGNUP_SETUP.md).
- [All current guides](docs/1.Directory.md), [release history](docs/CHANGELOG.md),
  [validation status](docs/ANDROID_TEST_STATUS.md) and [cleanup record](docs/MAINTENANCE.md).

The [UI/UX handover](docs/uiux-handover/README.md) and
[implementation decisions](docs/uiux-handover/IMPLEMENTATION.md) explain the
shared dark/teal design, Manrope typography and platform adaptations.

## Current features

- Partial ticker/company search runs only on Enter or Submit. Selecting a match
  downloads history; typing does not make requests. Supported US/SG stocks and
  ETFs have bundled company/issuer logos or an initials fallback.
- Full available history, persistent search/price caches and visible connection
  errors. Reopening the app does not clear data.
- Home, Charts, Alerts and Settings tabs with grouped saved SMAs, custom names, twelve
  persistent colours, Hide/Show, notification switches and a ten-entry archive.
- Saving a new SMA opens the saved lines drawer. Edit beside the line name
  opens the same name and colour editor as the Charts list.
- Android Charts puts New target signals per year above Saved lines. Saved rows
  show their target and include the period under a custom name. A new result
  previews a free colour and keeps it when saved. Settings omits Market Data and
  the web owner-setup footer link;
  web backup/import/restore remain under Saved lines.
- Live targets use **365 calendar days per year**, including weekends/holidays.
  This is the closest historical annualized average, not a guaranteed annual
  quota. SMA (X days) means X trading observations. Saved periods stay fixed.
- [Price history used](docs/CUSTOM_PRICE_HISTORY.md) defaults to All available.
  Choose a preset or custom dates before calculation or refine an existing result.
  Custom dates are frozen when saved; Update preserves settings, while Save as a
  new line keeps both and starts the new line with alerts on.
- Charts offer 3M/6M/9M/1Y/3Y/5Y/Max, smooth two-finger pinch and one-finger EOD
  inspection of the daily close and every visible SMA. Visible endpoint changes show currency/% values and direction
  arrows; a pinched view shows actual endpoint dates. Android draws complete
  price and SMA strokes on long charts and keeps them opaque during date edits.
- Backtesting compares crossing entries, equal-period DCA and the representative
  result of 500 random samples. All three invest the same amount. The table
  distinguishes a gain on the investment from an advantage over crossings. [Exact rules](APP_SUMMARY.md).
- The live guided example uses Vanguard S&P 500 ETF (VOO), initially 4/year and
  Max. Android reuses the full Charts screen, including the price/status, history
  controls, comparison table and crossing list, matching the web guide.
  Finish restores the original analysis without changing saved lines or alerts. The upward-crossing app logo draws continuously during optimization;
  Back/Escape cancels and cached targets open immediately.
- Android has three phone signal types, daily scheduled checks and background
  diagnostics. [Schedules and testing](docs/ANDROID_DAILY_NOTIFICATIONS.md).

Prices and calculations use adjusted daily closes. Crossing prices are
interpolated daily-line intersections, not observed intraday trades. Fees,
taxes and currency movements are excluded from return comparisons. Frequency
matching is not a claim of profitability. Yahoo data remains for private use.

## iPhone web setup

Follow the [free Vercel + Supabase walkthrough](docs/PRIVATE_IPHONE_INSTALLATION.md).
The app opens without a password; saved lines stay on each device. The existing
`APP_PASSWORD` is only for owner setup/diagnostics at `/setup/login`.
After deployment, open `/setup` for key generation and the prepared scheduling SQL.
The first calculation downloads the Python runtime; stock lookups need connectivity.
Use saved-parameter export/import for backups. Free-service availability and iOS
settings control background alert reliability.

Optional email signup uses Vercel + Resend to forward submitted addresses to the
owner on each add, modify or remove. Notifications include source/version and
private active/removed address summaries. Rerun the email SQL to upgrade to protocol 2.
Follow the [email setup guide](docs/EMAIL_SIGNUP_SETUP.md) or open `/setup/email`.
Skip keeps the app usable without supplying an address.

## Development

Use Python 3.12 for desktop and the pinned Python 3.11 Linux toolchain for APK
validation. The Mac launcher installs the desktop dependencies:

```sh
bash run-desktop.command
```

For another desktop, create a virtual environment, install
`requirements-desktop.txt`, then run `python main.py`. Explicit offline fixtures
remain available through `bash run-desktop.command --demo`; they are separate
from real histories and saved parameters.

The [developer release checklist](docs/ANDROID_RELEASE_CHECKLIST.md) lists the
unit and all native UI gates. Keep signing keys, caches and local databases out
of Git. Install APK updates over the existing app; preserve its signing key and
package ID. [Signing guide](docs/ANDROID_SIGNING.md).

[Current screenshots and animation](docs/design/README.md) use controlled test
data. Retired mockups and older documents remain accessible in Git history.

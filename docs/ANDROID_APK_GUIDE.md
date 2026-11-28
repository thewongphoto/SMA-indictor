# Install and update the Android app

Current source/build tag: **0.20.1 / apk-v0.20.1**. Android builds run on GitHub;
your computer does not need to remain on. A queued or failed run is not an APK.

## Download

1. Sign in to GitHub and open
   [Build Android APK](https://github.com/thewongphoto/SMA-indictor/actions/workflows/android-debug.yml).
2. Select the run for **apk-v0.20.1**. Wait for a successful result. If you are
   testing an older successful build, record its version instead.
3. Under **Artifacts**, download **sma-android-test** and extract its ZIP.
   Install the signed release `.apk` from the `bin` folder. The package report
   and signing fingerprint are included; **sma-android-diagnostics** holds logs.
   GitHub's Releases page is not the download location for this workflow.
4. On your Android phone, open the APK from Files/Downloads and allow that app
   to install unknown apps if Android asks. In-place updates require the same
   signing identity; check the [0.14.0 signing audit](ANDROID_PACKAGE_SECURITY.md)
   before updating an older installation with important saved data.
5. Open Settings in Crosspoints and check **Version 0.20.1**.
   If it shows another version, the installed artifact is different.

Keep the same package/signing identity. Do not uninstall or clear app storage
as an update workaround: it can delete saved SMAs and downloaded prices. If
Android reports a signature mismatch, retain the old app and report the error.
[Signing preservation](ANDROID_SIGNING.md) explains the durable key setup.

If Play Protect says **Harmful app blocked**, keep protection enabled and follow
the [package security and review guide](ANDROID_PACKAGE_SECURITY.md). Package
hardening and a successful build do not establish that Google cleared the warning.

## First use

The app opens on Home without a selected company or fabricated prices.
Tap + Find SMA, type Apple/VOO/DBS and press Search or Enter. Select a matching
company/ETF, choose the target frequency/history and calculate. Tap Save; use
Home or Saved lines to return to exact saved parameters. Edit names/colours or
archive from Saved lines → Edit. Cancel discards edits; Home → Archive restores
an archived line. New target signals per year sits above Saved lines on Charts.

Use [the current data/request-log guide](YAHOO_ANDROID_TESTING.md) to check
network calls and persistence, [the app summary](../APP_SUMMARY.md) for chart
and comparison rules, and [the notification guide](ANDROID_DAILY_NOTIFICATIONS.md)
for phone permission, the three signal types and background tests.

No Google login, Gmail authorization or email recipient is required. The startup
portrait pairs the crossing logo with Crosspoints and “Automated alerts for
long-term investing”. It dismisses after the app renders its first frame.

## If the workflow fails

Open its first red step and download the available logs. Share the run URL,
version/tag, failing step and final error. The always-uploaded
**sma-android-diagnostics** ZIP contains logs; APKs are published separately
only after package verification passes. Re-running an old tag uses
that tag's original code, not later fixes on main.

Completed fixes automatically receive a new Android build tag. A manual build
can also be started with **Run workflow → main**. Leave the one-time signing
migration checkbox unchecked except when following the signing guide.

Native iOS releases are paused. For the separate iPhone route, use
[the Vercel/PWA guide](PRIVATE_IPHONE_INSTALLATION.md); an APK cannot install on iPhone.

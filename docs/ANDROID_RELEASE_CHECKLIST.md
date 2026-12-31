# Android release checklist

Current source: **0.22.0**. Automatically publish completed, validated Android
changes unless the user asks to hold them. Native iOS releases are paused.
For web-only changes use the [platform release guide](PLATFORM_RELEASES.md):
keep the native version unchanged and push main without an `apk-v` tag. Before
every UI release review the affected flow against both platform implementations.

## Before publishing

1. Match `sma_analyzer/version.py` and `buildozer.spec`. Preserve package
   `org.thewongphoto.smaanalyzer`, signing identity and saved-data compatibility.
   From 0.20.0 the installed app's display name is **Crosspoints**.
2. Run unit tests with host validation requirements, then every UI gate below.
   Do not omit the offline/default startup test just because live fixtures pass.
3. Run `python -m scripts.check_repository_docs` and `git diff --check`.
4. Commit and push main with a fresh `apk-v*` tag. Confirm Git reports the
   successful remote update before describing it as published. Never overwrite
   released tags or create an `ios-v*` tag while native iOS releases are paused.
5. Check Actions for native compilation success. Only then describe its APK as
   ready to download. Source/tag publication alone is not that confirmation.
6. Require `scripts.verify_android_apk` after compilation: the actual certificate
   must match the retained key and the merged manifest must pass release policy.
   APK upload runs only after this check succeeds. Diagnostics remain separate.
   [Package security and Play Protect limits](ANDROID_PACKAGE_SECURITY.md).

```sh
python -m unittest discover -s tests -v
python -m scripts.smoke_ui
python -m scripts.smoke_ui --library-flow-only
python -m scripts.smoke_mobile_yahoo_ui
python -m scripts.smoke_ui_refinements
python -m scripts.smoke_ui_flow
python -m scripts.smoke_history_ui
python -m scripts.smoke_ui_redesign
python -m scripts.smoke_ui_signup
python -m scripts.smoke_startup_signup
python -m scripts.smoke_ui_motion
KCFG_GRAPHICS_MAXFPS=12 python -m scripts.smoke_ui_color_logos
python -m scripts.smoke_notification_jobs
```

Install `requirements-android.txt`, `requirements.txt` and
`requirements-validation.txt` in a separate Python 3.11 Linux environment for
APK host validation. The workflow supplies Xvfb/X11 and software GL. A headless
local run can use `SDL_VIDEODRIVER=offscreen LIBGL_ALWAYS_SOFTWARE=1` with writable
KIVY_HOME and XDG_CACHE_HOME directories. These are fixture tests, not live API
or phone delivery tests. [Native source pins](MOBILE_NATIVE_SOURCES.md).

The Ubuntu 22.04 workflow uses `bash scripts/install_android_deps.sh` for
signed HTTPS repositories and fresh package indexes. Its setup log is retained
as `android-deps.log` even when dependency installation fails. Do not disable
APT signature or TLS verification to work around a mirror/network failure.

## Physical phone checks

| Area | Expected behaviour |
| --- | --- |
| Upgrade | Install over the existing app; saved periods, colours, names, cache and alert choices survive. |
| Startup | Cold launch shows the Crosspoints portrait and tagline until Home or the optional welcome is ready. Check on Android 12+ and on older supported versions where available. |
| Search | No keystroke requests; Enter/Submit searches; selection loads real adjusted history; stale responses cannot replace newer selections. |
| Parameters | Selection and target share one page; keyboard stays usable; matching saved/cached choices open immediately. |
| Price history | All available default; presets/custom dates validate before applying; Cancel leaves dates unchanged; window changes stay stale until Recalculate. Update preserves settings; New keeps both with alerts on. |
| Calculation | Continuous logo paths/plus, dimmed background, responsive native Back cancellation. |
| Library | All companies/SMAs appear, start collapsed, and retain colours/visibility/preferences; View uses the exact period. Check scroll and expand/collapse with a populated watchlist. |
| Saved lines editor | New target signals per year precedes Saved lines. After Save, Edit is beside each name and above the push switch. Done applies the chosen name and colour; Cancel returns to the drawer and discards the draft. |
| Chart inspector | Inspect a trading day with several lines visible. The readout gives the daily close and a value for each visible SMA. Hide the selected line and check that its value disappears. |
| Chart | Open strokes reach the final QQQ picker and D05.SI Max sessions without diagonal artifacts. VOO strokes remain opaque when the date change requires recalculation. Check pinch, EOD inspection and readable dates. |
| Backtest/guide | Independent horizons, Custom input, ending values, own returns and gaps against crossings, including zero buys, VOO default 4/year and Max. |
| Full guide | Intro/Finish, price/status, chart/ranges, signals/history, comparison table, random statistic and crossing list match the web reference. Finish/Back/late completion preserve original analysis and alert settings. |
| Sheets/navigation | Settings top-right; archive/help/saved drawer animation; Back dismisses editor/sheet before page navigation. |
| Persistence | Restart and offline saved View retain data; explicit market-cache clear keeps saved parameters. |
| Notifications | All three types, manual test, bound-service background test and four SGT schedules; disabled settings respected. |
| Settings | Market Data card absent on both apps; web owner setup link absent. Web backup/import/restore remain in Saved lines. Maintainer diagnostic fixtures still exclude secrets and cover duplicate/failure/expiry paths. |

Record the actual artifact version, device/Android version and observed results.
Do not carry a result from an older APK forward as if the new build was tested.

For the 0.14 UI redesign, also run `python -m scripts.smoke_ui_redesign`,
`npm ci --prefix web`, `npm run build --prefix web`, and
`python -m scripts.smoke_web` (requires Playwright Chromium). Browser checks include the isolated worker, real local Python runtime and
WebKit chart inspection (`python -m scripts.smoke_chart_webkit`). Install both
Chromium and WebKit with Playwright. All email delivery remains disabled/mocked. Native iOS remains
paused; do not trigger its workflow for the web app.

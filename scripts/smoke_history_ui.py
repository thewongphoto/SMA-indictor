"""Frozen training history, stale results and explicit save choices in Kivy."""
from math import sin
from pathlib import Path

from kivy.core.window import Window
from PIL import Image
from scripts.smoke_ui_flow import FlowSmoke,temporary
from scripts.smoke_ui import Pointer
from scripts.yahoo_test_data import NOW, bars_ending
from sma_analyzer.appearance import mapped
from sma_analyzer.engine import simple_moving_average
from sma_analyzer.history_ui import HistoryMini
from sma_analyzer.palette import line_color
from sma_analyzer.theme import PRICE
from sma_analyzer.yahoo import security_from_quote


def check_stroke(path, values, rect, limits, color, tolerance):
    """Read the actual GL pixels for overflow chords and a missing right edge."""
    left, bottom, width, height = rect
    low, high = limits
    envelope = {}
    for index, price in enumerate(values):
        if price is None:
            continue
        x = round(left + index / (len(values) - 1) * width)
        y = bottom + (price - low) / (high - low) * height
        lower, upper = envelope.get(x, (y, y))
        envelope[x] = min(lower, y), max(upper, y)
    color = tuple(round(255 * component) for component in mapped(color)[:3])
    with Image.open(path) as image:
        rgb = image.convert('RGB')
        points = {(x, rgb.height - 1 - y) for y in range(rgb.height) for x in range(rgb.width)
                  if max(abs(a - b) for a, b in zip(rgb.getpixel((x, y)), color)) <= 2}
    assert len(points) > width / 2, (path, color, len(points))
    for x, y in points:
        nearby = [envelope[i] for i in range(x - 2, x + 3) if i in envelope]
        assert nearby and min(lo for lo, _ in nearby) - tolerance <= y <= max(hi for _, hi in nearby) + tolerance, (path, x, y)
    latest = bottom + (values[-1] - low) / (high - low) * height
    assert any(abs(x - (left + width)) <= 2 and abs(y - latest) <= 3 for x, y in points), (path, latest)


class HistorySmoke(FlowSmoke):
    def history_fixture(self, ticker, name, count):
        singapore = ticker.endswith('.SI')
        security = security_from_quote(dict(symbol=ticker, longname=name, exchange='SES' if singapore else 'NMS',
                                             quoteType='EQUITY' if singapore else 'ETF'))
        bars = bars_ending(count=count)
        # A distinct trough makes any first-to-last chord visible. Small daily
        # variations exercise Kivy's thick-line joins on several decades of data.
        for i, bar in enumerate(bars):
            price = 32 + 38 * (2 * i / (count - 1) - 1)**2 + .4 * sin(i * 1.13)
            bar.update(close=price + 1, adj_close=price)
        self.cache.merge_history(security, bars, NOW.timestamp(), replace=True)
        return self.provider._dataset(security)

    def chart_regressions(self, out):
        ui, model = self.screen, self.screen.model
        qqq = self.history_fixture('QQQ', 'Invesco QQQ Trust', 7300)
        model.apply_dataset(qqq)
        ui.refresh()
        ui.show_history_picker()
        yield lambda: ui.price_history_sheet.progress == 1
        ui.history_presets['Custom dates'].dispatch('on_release')
        assert ui.history_to.text == qqq.dates[-1] and '7,300 trading days' in ui.history_readout.text
        mini = next(widget for widget in ui.price_history_sheet.content.children if isinstance(widget, HistoryMini))
        mini_file = out / 'qqq-custom-preview.png'
        mini.export_to_png(str(mini_file))
        from kivy.metrics import dp
        inset = dp(2)
        check_stroke(mini_file, qqq.prices, (inset, inset, mini.width - 2 * inset, mini.height - 2 * inset),
                     (min(qqq.prices), max(qqq.prices)), PRICE, 3)
        ui.price_history_sheet.dismiss()
        yield lambda: ui.price_history_sheet.parent is None
        assert not model.history_start

        sgx = self.history_fixture('D05.SI', 'DBS Group Holdings Ltd', 9500)
        model.apply_dataset(sgx)
        result = model.result_for_dataset(sgx, 158, 4)
        model.apply_result(result)
        ui.refresh()
        ui.show_results()
        yield lambda: not ui.manager.transition.is_active
        ui.timeline_selector.buttons['Max'].dispatch('on_release')
        chart = ui.chart
        assert chart.viewport.bounds == (0, len(sgx.prices) - 1)
        chart_file = out / 'd05-max.png'
        chart.export_to_png(str(chart_file))
        left, bottom, width, height = chart.plot_rect
        rect = (left - chart.x, bottom - chart.y, width, height)
        check_stroke(chart_file, sgx.prices, rect, chart._display_limits, PRICE, 3)
        check_stroke(chart_file, result.sma, rect, chart._display_limits, chart.line_color(chart.series[-1], 0), 8)
        ui.scroll.scroll_to(chart, padding=10, animate=False)
        ui.scroll.update_from_scroll()
        for index in (4683, len(sgx.prices) - 1):
            x = left + index / (len(sgx.prices) - 1) * width - .001
            touch = Pointer(*chart.to_window(x, bottom + height * .5))
            touch.down()
            touch.up()
            info = chart.inspection
            assert info and (info['index'], info['date']) == (index, sgx.dates[index]), info
            (_, value), = info['lines']
            assert (info['price'], value) == (sgx.prices[index], result.sma[index])
        self.checked('QQQ Custom shows the entire 7,300-session open stroke; D05.SI Max draws both complete 9,500-session strokes and inspects exact daily closes and SMA values')

        voo = self.history_fixture('VOO', 'Vanguard S&P 500 ETF', 720)
        model.apply_dataset(voo)
        store = model.store
        for period, target in ((158, 4), (68, 12), (92, 5)):
            store.save(voo.counter, voo.scenario, period, target)
        first, _, hidden = model.saved_lines()
        store.set_color(hidden.id, 3)  # The usual fourth automatic colour.
        store.set_visible(hidden.id, False)
        model.apply_result(model.result_for_dataset(voo, 158, 4))
        ui.refresh()
        assert voo.dates[-1] in ui.quote_date.text and 'USD' in ui.quote_date.text
        self.provider.failed_refreshes.add(voo.counter)
        model.dataset = self.provider.cached_data(model.security(voo.counter))
        ui.refresh()
        assert 'Refresh failed' in ui.quote_date.text and 'Cached' in ui.quote_date.text
        assert any('Refresh failed' in getattr(widget, 'text', '') for widget in ui.landing_saved_panel.walk())
        assert any(getattr(widget, 'text', '') == 'Retry VOO prices' for widget in ui.landing_saved_panel.walk())
        self.provider.failed_refreshes.clear()
        model.dataset = voo
        ui.refresh()
        assert any(getattr(widget, 'text', '') == 'SMA (158 days)\n4 signals/year' for widget in ui.inline_lines.walk())
        store.rename(first.id, 'Weekly play')
        ui.refresh()
        assert any(getattr(widget, 'text', '') == 'Weekly play\nSMA (158 days) · 4 signals/year' for widget in ui.inline_lines.walk())
        assert any(getattr(widget, 'text', '') == 'New target signals per year' for widget in ui.detail_signals.children)
        ui.detail_frequency_buttons[6].dispatch('on_release')
        assert ui.save_button.disabled and model.result is None
        ui.detail_optimize_button.dispatch('on_release')
        yield lambda: not ui.busy
        assert model.result.target_frequency == 6 and model.current_saved_line() is None
        existing_colors = {line_color(store.line_color_index(line)) for line in model.saved_lines()}
        preview = chart.line_color(chart.series[-1], 0)
        assert preview not in existing_colors
        assert ui.match_target.text.splitlines()[-1] == '6'
        assert ui.match_average.text.endswith(f'{model.result.actual_annual_frequency:.1f}')
        assert 'per year' in ui.match_title.text and 'Counts vary' in ui.match_gap.text
        assert chart.series[-1].preview and any('Preview' in label for label in ui.legend_labels)
        chart.export_to_png(str(out / 'preview.png'))
        ui.save_button.dispatch('on_release')
        saved = model.current_saved_line()
        assert len(model.saved_lines()) == 4 and saved is not None
        assert not chart.series[-1].preview
        assert line_color(store.line_color_index(saved)) == preview == chart.line_color(chart.series[-1], 0)
        ui.saved_sheet.dismiss(animate=False)
        chart.set_timeline('Max')

        def inspect(fraction):
            ui.scroll.scroll_to(chart, padding=10, animate=False)
            ui.scroll.update_from_scroll()
            x, y, w, h = chart.plot_rect
            touch = Pointer(*chart.to_window(x + fraction*w, y + h/2))
            touch.down()
            touch.up()
            return {line.name: value for line, value in chart.inspection['lines']}

        assert len(inspect(.9999)) == 3
        ui.inline_line_controls[hidden.id]['visibility'].active = True
        readings = inspect(.9999)
        expected_values = {line.display_name: simple_moving_average(voo.prices, line.period)[-1]
                           for line in model.saved_lines()}
        assert chart.inspection['date'] == voo.dates[-1] and readings == expected_values
        chart.export_to_png(str(out / 'voo-four-sma-inspection.png'))
        ui.inline_line_controls[saved.id]['visibility'].active = False
        assert {line.name for line, _ in chart.inspection['lines']} == expected_values.keys() - {saved.display_name}
        assert all(value is None for value in inspect(.0001).values())
        ui.inline_line_controls[saved.id]['visibility'].active = True
        self.checked('touch inspection reports actual close and all four visible SMA values, omits the hidden active SMA, and preserves unavailable warm-up values')

        pngs = []
        chart.set_timeline('1Y')
        for stale in (False, True):
            if stale:
                ui.show_history_picker()
                yield lambda: ui.price_history_sheet.progress == 1
                ui.history_presets['Custom dates'].dispatch('on_release')
                ui.history_from.text = voo.dates[40]
                ui.history_to.text = voo.dates[-60]
                ui.history_apply.dispatch('on_release')
                yield lambda: ui.price_history_sheet.parent is None
                assert model.history_stale and ui.save_button.disabled
                assert 'Recalculate to match' in ui.detail_note.text
            assert chart.opacity == 1
            path = out / ('voo-stale-plot.png' if stale else 'voo-before-plot.png')
            chart.export_to_png(str(path))
            with Image.open(path) as image:
                pngs.append(image.tobytes())
        assert pngs[0] == pngs[1], 'Changing the date draft repainted VOO with different strokes'
        self.checked('VOO remains opaque on date changes, retains the recalculation notice, labels saved lines with their own period and target, and saves the unused preview colour unchanged')

    def steps(self):
        yield from super().steps()
        ui=self.screen;model=ui.model
        out=Path('artifacts/history-ui');out.mkdir(parents=True,exist_ok=True)
        old=model.current_saved_line();assert old
        model.store.set_notifications(old.id,'phone',False)
        model.store.set_line_alert(old.id,'monitor_start',False)
        model.store.rename(old.id,'My preserved line');model.store.set_color(old.id,2)
        ui.refresh();old=model.current_saved_line();color=model.store.line_color_index(old)
        assert ui.price_history_button.parent is ui.preference_body
        ui.show_history_picker();yield lambda:ui.price_history_sheet.progress==1
        ui.history_presets[3].dispatch('on_release')
        ui.price_history_sheet.dismiss();yield lambda:ui.price_history_sheet.parent is None
        assert model.history_start=='' and not model.history_stale
        ui.show_history_picker();yield lambda:ui.price_history_sheet.progress==1
        dates=model.dataset.dates;original=model.result;calls=len(self.client.calls)
        ui.history_presets['Custom dates'].dispatch('on_release')
        ui.history_from.text=dates[-2];ui.history_to.text=dates[-1]
        yield from self.frames()
        assert ui.history_apply.disabled and '4 trading days' in ui.history_readout.text
        ui.history_from.text=dates[80];ui.history_to.text=dates[-80]
        yield from self.frames()
        assert not ui.history_apply.disabled
        ui.price_history_sheet.export_to_png(str(out/'picker.png'))
        ui.history_apply.dispatch('on_release');yield lambda:ui.price_history_sheet.parent is None
        assert model.history_stale and model.result is original
        assert ui.save_button.disabled and 'Recalculate' in ui.detail_optimize_button.text
        assert len(self.client.calls)==calls
        ui.show_results();yield from self.frames()
        ui.export_to_png(str(out/'stale.png'))
        ui.on_detail_optimize();yield lambda:not ui.busy
        assert model.result.history_start==dates[80] and not model.history_stale
        assert model.result.history_end==dates[-80]
        assert ui.backtest_subcaptions["crossings"].text == f"SMA ({model.result.period} days) · {dates[80][:4]}–{dates[-80][:4]}"
        ui.on_save();yield lambda:ui.history_save_sheet.progress==1
        ui.history_save_sheet.export_to_png(str(out/'save-choice.png'))
        ui.history_save_buttons['Update this line'].dispatch('on_release');yield lambda:ui.history_save_sheet.parent is None
        updated=model.store.get_line(old.id)
        assert updated.custom_name=='My preserved line' and not updated.push_enabled and not updated.alert_start
        assert model.store.line_color_index(updated)==color and updated.history_start==dates[80]
        assert ui.backtest_subcaptions["crossings"].text == "My preserved line"
        ui.show_history_picker();yield lambda:ui.price_history_sheet.progress==1
        ui.history_presets[None].dispatch('on_release');ui.history_apply.dispatch('on_release');yield lambda:ui.price_history_sheet.parent is None
        ui.on_detail_optimize();yield lambda:not ui.busy
        ui.on_save();yield lambda:ui.history_save_sheet.progress==1
        ui.history_save_buttons['Save as a new line'].dispatch('on_release');yield lambda:ui.history_save_sheet.parent is None
        fresh=model.current_saved_line();assert fresh and fresh.id!=old.id
        assert ui.saved_sheet.is_open and ui.saved_rows[fresh.id]['edit'].text == 'Edit'
        assert fresh.push_enabled and fresh.alert_buy and fresh.alert_monitor and fresh.alert_start
        assert model.store.get_line(old.id)==updated
        assert len(self.client.calls)==calls
        ui.show_library();ui.expanded_saved_securities.add(model.dataset.counter);ui._refresh_saved();yield from self.frames()
        ui.export_to_png(str(out/'home.png'))
        ui.show_settings();ui.show_results();yield from self.frames()
        self.checked('history is available before calculation; real limits block short dates, selection makes results stale without requests, explicit recalc preserves full prices, Update keeps identity/name/colour/alerts, New keeps both with alerts on')
        yield from self.chart_regressions(out)

if __name__=='__main__':
    app=HistorySmoke();app.run();temporary.cleanup();raise SystemExit(1 if app.failed else 0)

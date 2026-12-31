"""Real Kivy gesture/layout checks over controlled mobile HTTP responses.

No live provider calls and no user cache. Screenshots are test data, not market
observations. Pinches use the actual window/ScrollView/grab coordinate pipeline.
"""
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput

from scripts.smoke_mobile_yahoo_ui import MobileYahooSmoke,temporary
from scripts.smoke_ui import Pointer
from sma_analyzer.app import AnalyzerScreen,CustomValueField
from sma_analyzer.model import AnalyzerModel
from sma_analyzer.storage import LineStore
from sma_analyzer.palette import line_color
from sma_analyzer.backtest import period_sessions
from sma_analyzer.chart_comparison import visible_price_change, comparison_period
from sma_analyzer.widgets import GAIN_COLOR, LOSS_COLOR


class RefinementSmoke(MobileYahooSmoke):
    title = "UI refinements · controlled HTTP test data"

    def frames(self,count=8):
        for _ in range(count):
            yield lambda:True

    def capture(self,name,widget=None):
        root=Path("artifacts/ui-0.9")
        root.mkdir(parents=True,exist_ok=True)
        (widget or self.screen).export_to_png(str(root/(name+".png")))

    def steps(self):
        ui=self.screen
        yield lambda:not ui._source_check_busy
        for width,height in ((320,640),(440,920)):
            Window.size=(width,height)
            for page in ui.pages:
                ui._navigate(page)
                yield from self.frames(3)
                tab=ui.tab_buttons["settings"]
                assert tab.text=="Settings" and tab.center_x>ui.center_x
                assert tab.right<=ui.right and tab.height>=dp(44)
                assert ui.manager.y>=ui.tab_bar.top-.5
        self.checked("four labelled tabs stay accessible on every screen at phone widths")
        ui.show_library()
        original_model=ui.model
        ui.show_guide()
        yield lambda:not ui.guide_busy
        assert not ui.guide_lesson.dataset.is_simulated
        assert ui.guide_lesson.dataset.counter=="YAHOO:VOO"
        assert "Vanguard S&P 500 ETF (VOO)" in ui.guide_status.text
        assert original_model.dataset.counter=="UNSELECTED"
        assert ui.guide_chart.viewport.dates==ui.guide_lesson.dataset.dates
        assert ui.guide_chart.prices==tuple(b["adj_close"] for b in self.client.bars)
        assert ui.guide_chart.price_label=="Adj. close"
        assert ui.guide_lesson.result.calendar_days is not None
        assert ui.guide_target.text=="4 / year" and ui.guide_lesson.result.target_frequency==4
        assert ui.guide_backtest_period.text=="Max" and ui.guide_lesson.report.start==0
        review=Path('artifacts/guide-ui');review.mkdir(parents=True,exist_ok=True)
        (review/'reference.json').write_text(json.dumps(dict(target=4,period=ui.model.result.period,
            horizon=ui.backtest_period.text,price=ui.detail_price.text,
            ending_values=[ui.backtest_values[k].text for k in ('crossings','dca','random')],
            returns=[label.text for label in ui.backtest_returns.values()],
            gaps=[label.text for label in ui.backtest_gaps.values()],
            relative=[label.text for label in ui.backtest_differences.values()],
            intro=True,status=True,chart=True,ranges=True,history=True,signals=True,
            backtest=True,gains=True,random_stat=True,crossing_list=True)))
        yield from self.frames()
        self.capture("guide-max",ui.guide_content)
        ui.appearance_buttons['light'].dispatch('on_release');yield from self.frames()
        self.capture('guide-light',ui.guide_content)
        ui.appearance_buttons['dark'].dispatch('on_release');yield from self.frames()
        lesson_data,lesson_result=ui.guide_lesson.dataset,ui.guide_lesson.result
        calls=len(self.client.calls)
        with patch.object(ui.market_executor,"submit",side_effect=AssertionError("Horizon changes must reuse the lesson")):
            for label in ("1Y","3Y","5Y","Max"):
                ui.guide_backtest_period._dropdown.select(label)
                sessions=period_sessions(label,"",len(lesson_data.prices),lesson_data.dates)
                assert ui.guide_lesson.report.start==len(lesson_data.prices)-sessions
                assert ui.guide_lesson.result is lesson_result
            ui.guide_backtest_period._dropdown.select("Custom")
            yield lambda:ui.guide_backtest_custom_holder.progress==1
            assert isinstance(ui.guide_backtest_years,CustomValueField)
            ui.guide_backtest_years.text="1.5"
            ui.guide_backtest_years.dispatch("on_text_validate")
            assert ui.guide_lesson.report.start==len(lesson_data.prices)-period_sessions("Custom","1.5",len(lesson_data.prices),lesson_data.dates)
            for width in (320,440):
                Window.size=(width,920)
                yield from self.frames()
                assert ui.guide_backtest_heading.y>=ui.guide_backtest_period.top
                assert ui.guide_backtest_period.right<=ui.guide_content.right
                assert all(button.width>=dp(44) and button.height>=dp(44) for button in ui.guide_backtest_period.buttons.values())
                assert ui.guide_backtest_years.width>=dp(44)
                self.capture("guide-custom-"+str(width),ui.guide_content)
            with patch.object(ui.guide_scroll,"scroll_to",wraps=ui.guide_scroll.scroll_to) as reveal:
                ui.guide_backtest_years.focus=True
                yield from self.frames()
                assert reveal.call_args.args[0] is ui.guide_backtest_years
                assert ui.handle_back() and not ui.guide_backtest_years.focus
                assert ui.manager.current=="results"
            ui.guide_backtest_years.text="invalid"
            ui.guide_backtest_years.dispatch("on_text_validate")
            assert "positive number of years" in ui.guide_values.text
            ui.guide_backtest_period._dropdown.select("Max")
        assert len(self.client.calls)==calls and original_model.dataset.counter=="UNSELECTED"
        # The 337-day example gains money in every row, yet both alternatives lag.
        ui.guide_target._dropdown.select("12 / year")
        ui.on_detail_optimize()
        yield lambda:not ui.busy
        ui.guide_backtest_period._dropdown.select("1Y")
        assert ui.guide_lesson.result.period == 337
        assert ui.backtest_heading.text == "$500 invested per strategy"
        assert [v.text for v in ui.backtest_values.values()] == ["$533.65", "$508.70", "$524.58"]
        assert [v.text for v in ui.backtest_returns.values()] == ["+6.7%", "+1.7%", "+4.9%"]
        assert ui.backtest_baseline.text == "Baseline"
        assert [v.text for v in ui.backtest_gaps.values()] == ["−$24.95", "−$9.07"]
        assert [v.text for v in ui.backtest_differences.values()] == ["−4.7%", "−1.7%"]
        for width in (320, 390):
            Window.size=(width,844)
            yield from self.frames()
            self.capture(f"comparison-{width}",ui.table_panel)
            for value in (*ui.backtest_values.values(), *ui.backtest_gaps.values()):
                assert value.texture_size[1] <= value.height + 1
        Window.size=(440,920)
        ui.guide_backtest_period._dropdown.select("Max")
        ui.guide_target._dropdown.select("6 / year")
        ui.on_detail_optimize()
        yield lambda:not ui.busy
        assert ui.guide_lesson.result.target_frequency==6 and ui.guide_backtest_period.text=="Max"
        assert ui.manager.current=='results' and ui.guide_intro.parent is ui.content
        assert ui.detail_price.text.startswith('$') and 'day line' in ui.detail_summary.text
        assert ui.guide_gestures.parent is ui.plot_panel
        assert ui.detail_signals.parent is ui.content and ui.table_panel.parent is ui.content
        assert all(v.text.startswith('$') for v in ui.backtest_values.values())
        assert all(v.text.endswith('%') for v in ui.backtest_returns.values())
        assert 'random samples' in ui.backtest_note.text
        assert ui.save_button.disabled and ui.save_button.opacity==0
        before_lines=original_model.store.list_all_lines()
        ui.on_save();assert original_model.store.list_all_lines()==before_lines
        ui.show_more_crossings();yield from self.frames()
        assert ui.manager.current=='crossovers'
        ui.go_back();yield from self.frames()
        assert ui.guide_active and ui.manager.current=='results'
        ui.show_history_picker();yield lambda:ui.price_history_sheet.progress==1
        ui.history_presets[3].dispatch('on_release');ui.history_apply.dispatch('on_release')
        yield lambda:ui.price_history_sheet.parent is None
        assert ui.model.history_stale
        ui.on_detail_optimize();yield lambda:not ui.busy
        assert ui.model.result.history_start and not ui.model.history_stale
        assert len(self.client.calls)==calls
        self.capture('guide-full-detail',ui.content)
        ui.finish_guide()
        assert ui.model is original_model
        assert original_model.store.list_all_lines()==before_lines
        from concurrent.futures import Future
        pending=Future()
        with patch.object(ui.market_executor,'submit',return_value=pending):
            ui.show_guide();assert ui.guide_busy
            ui.finish_guide()
            pending.set_result(ui.guide_lesson)
            yield from self.frames()
            assert not ui.guide_active and ui.model is original_model and ui.guide_intro.parent is None
        self.checked("live guided lesson downloads actual provider data without changing selection")
        self.checked("guide starts at 4/year and Max; every horizon and Custom reuse cached data/SMA, and other frequencies remain selectable")
        ui.show_search()
        ui.security_search.text="apple"
        ui.submit_security_search()
        yield lambda:not ui.search_busy
        ui.select_security_match(ui.search_results[0])
        yield lambda:not ui.history_loading
        assert ui.custom_toggle.parent is None
        ui.on_optimize()
        yield lambda:not ui.busy
        result=ui.model.result
        from datetime import date
        elapsed=(date.fromisoformat(ui.model.dataset.dates[-1])-
                 date.fromisoformat(ui.model.dataset.dates[result.period-1])).days
        assert result.calendar_days==elapsed
        assert result.actual_annual_frequency==result.crossing_count*365/elapsed
        assert ui.plot_subtitle.text=="USD adjusted daily close\nDividends and splits included"
        assert ui.guide_price_note.text=="USD adjusted daily close\nDividends and splits included"
        assert not hasattr(ui,"explanation")
        ui.scroll.scroll_to(ui.timeline_selector,animate=False)
        yield from self.frames()
        assert tuple(ui.timeline_selector.values)==("3M","6M","9M","1Y","3Y","5Y","Max")
        assert all(button.width>=dp(44) and button.height>=dp(44) for button in ui.timeline_selector.buttons.values())
        ui.timeline_strip.export_to_png("artifacts/ui-0.9/chart-views.png")
        for label in ("3M","6M","9M"):
            ui.timeline_selector._dropdown.select(label)
            assert ui.chart.timeline==label
            assert ui.chart.viewport.end==len(ui.model.dataset.prices)-1
            assert ui.chart_change.change==visible_price_change(ui.chart.prices,ui.chart.viewport.bounds)
            assert ui.chart_change.period_label.text=="PAST "+label
            if label=="3M":
                yield from self.frames()
                self.capture("chart-3m")
        ui.timeline_selector._dropdown.select("1Y")
        self.checked("three month presets work through the chart selector and result captions contain only the requested copy")
        calls=len(self.client.calls)
        ui.show_parameters()
        with patch.object(ui.executor,"submit",side_effect=AssertionError("must reuse cached analysis")):
            ui.on_optimize()
        assert ui.manager.current=="results" and ui.model.result==result and not ui.busy
        assert len(self.client.calls)==calls
        self.checked("Optimize instantly reuses an unsaved cached target with no fetch/optimizer")
        data=ui.model.dataset
        ui.model.store.save(data.counter,data.scenario,9,6)
        ui.model.store.save(data.counter,data.scenario,29,12)
        ui.show_parameters()
        ui.target.text="6 / year"
        with patch.object(ui.executor,"submit",side_effect=AssertionError("must reuse saved period")):
            ui.on_optimize()
        assert ui.model.result.period==9 and ui.model.viewing_saved
        assert len(self.client.calls)==calls
        self.checked("Optimize opens matching saved target's exact period without a calculation")
        ui.expanded_saved_securities.add(data.counter)
        ui.refresh()
        for saved in ui.model.saved_lines():
            ui.on_view_saved(saved)
            yield lambda:not ui.history_loading
            actual={line.period:ui.chart.line_color(line,i) for i,line in enumerate(ui.chart.series)}
            assert actual=={9:line_color(0),29:line_color(1)}
            assert ui.saved_rows[saved.id]["swatch"].ink==actual[saved.period]
        self.checked("both saved SMA colors and swatches stay fixed when selection changes")
        ui.saved_sheet.dismiss(animate=False)
        ui.chart.set_timeline("Max")
        yield from self.frames()
        self.capture("results")
        self.capture("search-plus",ui.new_security_button)
        assert not hasattr(ui,"saved_menu_button")
        ui.new_security_button.dispatch("on_release")
        assert ui.manager.current=="search"
        ui.show_results()
        self.checked("the theme-native search-plus opens Choose a security; Saved SMAs has no hamburger")
        ui.backtest_period._dropdown.select("3Y")
        report=ui.backtest_report
        assert ui.backtest_heading.text == f"${report.crossings.invested:,.0f} invested per strategy"
        assert ui.backtest_contribution.text.startswith(f"{len(report.crossings.indices)} buys each · ")
        assert ui.backtest_unit.text=="$100 per buy"
        assert ui.backtest_returns["crossings"].text == f"{report.crossings.return_percent:+.1f}%".replace("-", "−")
        assert all(label.text.endswith("%") for label in ui.backtest_differences.values())
        yield from self.frames()
        self.capture("backtesting",ui.table_panel)
        loss=replace(report,crossings=replace(report.crossings,ending_value=report.crossings.invested*.9))
        with patch("sma_analyzer.app.compare_investments",return_value=loss):
            ui._refresh_backtest()
        assert ui.backtest_returns["crossings"].text == "−10.0%"
        assert ui.backtest_gaps["dca"].text.startswith("+$")
        original=ui.model.result
        ui.model.result=replace(original,events=())
        ui._refresh_backtest()
        assert all(v.text == "—" for v in ui.backtest_returns.values())
        assert all(v.text == "—" for v in ui.backtest_gaps.values())
        ui.model.result=original
        ui._refresh_backtest()
        self.checked("backtest shows returns, ending values and signed gaps across presets, losses and no purchases")
        for page in ui.pages:
            texts=[w.text.lower() for w in ui.pages[page].walk() if isinstance(w,(Label,TextInput))]
            assert not any("yahoo" in text or "simulat" in text for text in texts),page
        self.checked("all live screen text is free of provider branding and simulation labels")
        ui.show_results()
        ui.chart.set_timeline("1Y")
        ui.scroll.scroll_to(ui.chart,animate=False)
        yield from self.frames(10)
        chart=ui.chart
        initial=chart.viewport.bounds
        def location(fraction):
            left,bottom,width,height=chart.plot_rect
            return chart.to_window(left+fraction*width,bottom+.5*height)
        one,two=Pointer(*location(.35)),Pointer(*location(.65))
        one.down();two.down()
        # Only one pointer's MotionEvent is chart-local during grabbed dispatch.
        # Alternate the moving finger and allow Kivy to restore the other's coords.
        spans=[]
        for fraction in (.34,.33,.32,.31,.30):
            one.move_to(*location(fraction))
            yield from self.frames(2)
            spans.append(chart.viewport.end-chart.viewport.start)
        assert all(a>b for a,b in zip(spans,spans[1:])),spans
        assert max(a-b for a,b in zip(spans,spans[1:]))<.12*(initial[1]-initial[0])
        assert any(x!=round(x) for x in chart.viewport.bounds)
        two.move_to(*location(.75))
        yield from self.frames(5)
        one.up()
        bounds=chart.viewport.bounds
        two.move_to(*location(.80));two.up()
        assert chart.viewport.bounds==bounds and chart.inspection is None
        for left,right in zip(chart.axis_ticks,chart.axis_ticks[1:]):
            assert right.center-right.width/2>=left.center+left.width/2+dp(10)
        self.checked("pinch has continuous fractional ranges, stable mixed coordinates and no lift jump")
        expected=visible_price_change(chart.prices,bounds)
        assert ui.chart_change.change==expected
        assert ui.chart_change.period_label.text==comparison_period(expected,chart.dates,chart.timeline,True)
        assert ui.chart_change.amount.arrow.direction==expected.direction
        for width in (320,440):
            Window.size=(width,920)
            yield from self.frames(5)
            assert ui.chart_change.amount.right<=ui.chart_change.percent.x
            assert ui.chart_change.percent.right<=ui.chart_change.right+dp(1)
            assert ui.chart_change.period_label.right<=ui.chart_change.right+dp(1)
            self.capture("comparison-pinch-"+str(width),ui.plot_panel)
        calls=len(self.client.calls)
        for prices,color,direction,name in (((100,110),GAIN_COLOR,"up","gain"),
                                           ((100,90),LOSS_COLOR,"down","loss")):
            ui.chart_change.show(visible_price_change(prices,(0,1)),"USD","PAST 3M")
            yield from self.frames(3)
            assert tuple(ui.chart_change.amount.value_label.color)==color
            assert tuple(ui.chart_change.percent.value_label.color)==color
            assert ui.chart_change.amount.arrow.direction==ui.chart_change.percent.arrow.direction==direction
            self.capture("comparison-"+name,ui.chart_change)
        ui._refresh_chart_header()
        chart.reset_zoom()
        assert ui.chart_change.period_label.text=="PAST 1Y"
        assert len(self.client.calls)==calls
        self.checked("visible endpoint dollar/percent changes follow presets, pinch and reset, with matching arrows/colours, full dates and no network calls")
        self.capture("pinch",chart.parent)
        for i in range(130):
            self.cache.operation("history","AAPL","cache_hit",f"Test event {i}")
        ui.show_api_log()
        yield from self.frames(10)
        assert ui.api_log_entries.height>ui.api_log_scroll.height
        calls=len(self.client.calls)
        scroll=ui.api_log_scroll
        touch=Pointer(*scroll.to_window(*scroll.center))
        touch.down()
        for delta in (20,40,60,80,100):
            touch.move_to(*scroll.to_window(scroll.center_x,scroll.center_y+delta))
            yield from self.frames(1)
        touch.up()
        yield from self.frames(5)
        assert scroll.scroll_y<.99,scroll.scroll_y
        older=next(w for w in ui.api_log_popup.content.children if getattr(w,"text","")=="Load older calls")
        older.dispatch("on_release")
        yield from self.frames(8)
        assert "Test event 0" in ui.api_log_report
        assert len(self.client.calls)==calls
        assert "yahoo" not in ui.api_log_report.lower()
        self.capture("request-log",ui.api_log_popup)
        assert ui.handle_back()
        self.checked("request log scrolls with real touch and loads older calls without network")
        ui.show_search()
        ui.security_search.text="DBS"
        ui.submit_security_search()
        yield lambda:not ui.search_busy
        ui.select_security_match(ui.search_results[0])
        yield lambda:not ui.history_loading
        sg=ui.model.dataset
        ui.model.store.save(sg.counter,sg.scenario,9,6)
        ui.on_view_saved(ui.model.saved_lines()[0])
        assert ui.model.dataset.currency=="SGD" and "SGD adjusted daily close" in ui.plot_subtitle.text
        assert ui.backtest_values["crossings"].text.startswith("$")  # $ for every listing, by request
        assert ui.backtest_details.text==""
        assert ui.model.store.color_index(sg.counter,sg.scenario,9)==0
        self.checked("SG prices keep SGD on chart; USD price-return comparisons explicitly exclude FX")
        # A cold screen reconstructs saved groups, but never their expansion state.
        fresh=AnalyzerScreen(AnalyzerModel(LineStore(ui.model.store.path),self.provider))
        ui.close()
        Window.remove_widget(ui)
        Window.add_widget(fresh)
        self.root=self.screen=fresh
        yield from self.frames(10)
        assert fresh.manager.current=="library" and fresh.library_state=="populated"
        assert fresh.expanded_saved_securities==set()
        assert len(fresh.landing_security_groups)==2
        for groups in (fresh.saved_security_groups,fresh.landing_security_groups):
            assert all(group["body"].parent is None for group in groups.values())
        self.capture("library-collapsed")
        self.checked("cold launch collapses every saved security in both library and chart menus")

    def on_stop(self):
        self.screen.close()
        Path("artifacts/ui-refinements-smoke.json").write_text(json.dumps(
            {"passed":not self.failed,"checks":self.checks,
             "transport":"controlled HTTP fixtures; no physical-phone smoothness claim"},indent=2))


if __name__=="__main__":
    app=RefinementSmoke()
    app.run()
    temporary.cleanup()
    raise SystemExit(1 if app.failed else 0)

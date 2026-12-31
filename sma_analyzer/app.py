"""Portrait Kivy application with isolated data/calculation workers."""
from concurrent.futures import Future, ThreadPoolExecutor
import logging
import os
from pathlib import Path
import sqlite3
from dataclasses import replace
from datetime import datetime
import math
from threading import Event

from kivy.config import Config
from kivy.utils import platform

# A portrait desktop window is a convenient stand-in for the eventual phone UI.
if platform not in ("android", "ios"):
    Config.set("graphics", "width", "440")
    Config.set("graphics", "height", "920")
    Config.set("graphics", "resizable", "1")
    Config.set("input", "mouse", "mouse,disable_multitouch")

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.graphics.instructions import InstructionGroup
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.widget import Widget
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.stacklayout import StackLayout
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import Screen, ScreenManager
from .navigation import SavedLinesSheet, BottomSheet, SoftPageTransition, OptimizationOverlay

from .chart import ACTIVE_COLOR, MUTED, PRICE_COLOR, ChartScrollView, PriceChart
from .history_window import optimize_history
from .engine import optimize_sma
from .policy import maximum_sma_period,CALENDAR_DAYS_PER_YEAR
from .model import AnalyzerModel
from .guide import INTRODUCTION
from .settings import ALLOW_CUSTOM_TARGET, SCENARIOS, TARGET_FREQUENCIES
from .storage import LineStore
from .viewport import available_timelines
from .widgets import (TimelineSelector, RoundedSelector, LegendItem, LegendSymbol,
                      IconButton, IconSymbol, RuleSwitch, SecurityMatchButton,
                      SecurityIdentity, SecurityIdentityButton, SavedSecurityGroup)
from .widgets import PreferenceReveal, ColorOption, ChipSelector, BacktestNumber, StrategyHelp
from .theme import SUNKEN, BORDER, SURFACE as SURFACE_PANEL
from .watchlist import watchlist
from .backtest_text import backtest_span, dollars, signed_percent
from .notifications import evaluate_eod, evaluate_dataset_eod, deliver_alerts, AndroidNotifier, Alert
from .android_window import AndroidWindow
from .backtest import compare_investments, period_sessions
from .securities import Security, security_by_key, normalize_query
from .version import APP_VERSION
from .presentation import display_text
from .line_names import sma_label
from .palette import line_color as saved_color
from .palette import COLOR_CHOICES, COLOR_NAMES
from .chart_comparison import visible_price_change, comparison_period
from .widgets import ChartChangeSummary
from .app_logo import APP_LOGO

from .theme import BG, SURFACE as PANEL, TEXT, NEGATIVE as ERROR, ACCENT, CONTROL, ON_ACCENT, register_fonts
from .experience import Experience
from .guided_experience import GuidedExperience
register_fonts()


def phone_notifier_class():
    if platform == "ios":
        from .ios_runtime import IOSNotifier
        return IOSNotifier
    return AndroidNotifier


def phone_system_name():
    return "iOS" if platform == "ios" else "Android"

from .appearance import Color, Label, Button


class WrappedLabel(Label):
    def __init__(self, **kwargs):
        kwargs.setdefault("color", TEXT)
        kwargs.setdefault("font_size", sp(13))
        kwargs.setdefault("halign", "left")
        kwargs.setdefault("valign", "middle")
        super().__init__(size_hint_y=None, **kwargs)
        self.bind(width=self._wrap, texture_size=self._height)
        self._wrap()
        self._height()

    def _wrap(self, *_):
        self.text_size = (self.width, None)

    def _height(self, *_):
        self.height = self.texture_size[1] + dp(4)


class LabButton(Button):
    def __init__(self, primary=False, **kwargs):
        super().__init__(background_normal="", background_down="", background_color=(0, 0, 0, 0),
                         color=ON_ACCENT if primary else TEXT, font_size=sp(13), bold=True,
                         size_hint_y=None, height=dp(44), **kwargs)
        self.fill = ACCENT if primary else CONTROL
        with self.canvas.before:
            self._color = Color(*self.fill)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])
        self.bind(pos=self._draw, size=self._draw, state=self._draw, disabled=self._draw)

    def _draw(self, *_):
        self._rect.pos, self._rect.size = self.pos, self.size
        factor = 0.55 if self.disabled else 0.8 if self.state == "down" else 1
        self._color.rgba = (*self.fill[:3], factor)


class Panel(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(10), padding=dp(14), **kwargs)
        self.bind(minimum_height=self.setter("height"))
        with self.canvas.before:
            self._panel_color = Color(*PANEL)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(16)])
        self.bind(pos=self._draw, size=self._draw)

    def _draw(self, *_):
        self._rect.pos, self._rect.size = self.pos, self.size


class ScreenPopup(Popup):
    """Center within the measured safe/keyboard viewport rather than Window."""
    def __init__(self,owner,**kwargs):
        self.owner=owner
        super().__init__(**kwargs)

    def _align_center(self,*_):
        if self._is_open:
            self.center=self.owner.center

    def open(self,*args,**kwargs):
        super().open(*args,**kwargs)
        self._align_center()


def choice(text, values):
    return RoundedSelector(text=text, values=values)


class EditingField(TextInput):
    """Keep focus through touch replay/IME layout; Done, Back or an action ends editing."""
    def __init__(self, **kwargs):
        kwargs.setdefault("unfocus_on_touch", False)
        kwargs.setdefault("write_tab", False)
        super().__init__(**kwargs)


class CustomValueField(EditingField):
    """The same dark, rounded numeric input for preferences and backtesting."""
    def __init__(self,**kwargs):
        defaults=dict(multiline=False,input_type="number",size_hint_y=None,height=dp(44),
                      font_size=sp(16),padding=(dp(10),dp(12)),background_normal="",background_active="",
                      background_color=(0,0,0,0),foreground_color=TEXT,cursor_color=PRICE_COLOR)
        defaults.update(kwargs)
        super().__init__(**defaults)
        # TextInput keeps its text color in canvas.before. Put our surface
        # behind those instructions so its border color cannot tint the text.
        self.field_layer=InstructionGroup()
        self.field_layer.add(Color(.12,.17,.23,1))
        self.field_surface=RoundedRectangle(radius=[dp(10)])
        self.field_layer.add(self.field_surface)
        self.field_border_color=Color(.22,.29,.37,1)
        self.field_layer.add(self.field_border_color)
        self.field_border=Line(width=dp(.8))
        self.field_layer.add(self.field_border)
        self.canvas.before.insert(0,self.field_layer)
        self.bind(pos=self._paint_field,size=self._paint_field,focus=self._paint_field)
        self._paint_field()

    def _paint_field(self,*_):
        self.field_surface.pos,self.field_surface.size=self.pos,self.size
        self.field_border.rounded_rectangle=(*self.pos,*self.size,dp(10))
        self.field_border_color.rgba=PRICE_COLOR if self.focus else (.22,.29,.37,1)


class DeviceFrame(FloatLayout):
    """All pages and the sheet share the same measured safe/keyboard viewport."""
    def __init__(self, screen, **kwargs):
        super().__init__(**kwargs)
        self.screen = screen
        self.metrics = None
        screen.size_hint = (None, None)
        self.add_widget(screen)
        self.bind(pos=self._arrange, size=self._arrange)

    def apply_metrics(self, metrics):
        self.metrics = metrics
        self._arrange()

    def _arrange(self, *_):
        bounds = (self.metrics.content_bounds(*self.size) if self.metrics else
                  (0, 0, *self.size))
        x, y, width, height = bounds
        self.screen.pos = (self.x+x, self.y+y)
        self.screen.size = (width, height)
        self.screen.keep_editor_visible()


class AnalyzerScreen(GuidedExperience, Experience, FloatLayout):
    def __init__(self, model, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(*BG)
            self._background = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._paint_background, size=self._paint_background)
        self.model = model
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sma")
        self.market_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="security")
        self.contact_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="contact")
        self._cancel_optimization = Event()
        self.yahoo_enabled = hasattr(model.data_provider, "cache")
        self.source_warning = WrappedLabel(text="", color=ERROR, font_size=sp(12))
        self._source_check_busy = False
        self.search_busy = False
        self.history_loading = False
        self._search_token = 0
        self._history_token = 0
        self._submitted_query = ""
        self._pending_security_key = None
        self._syncing_search = False
        self.search_results = ()
        self.security_match_buttons = []
        self.busy = False
        self.closed = False
        self._job = 0
        self._syncing_controls = False
        self._page_stack = ["library"]
        self._result_origin = "parameters"
        self.expanded_saved_securities = set()
        self._watchlist_prices = {}
        self._rendered_home = self._rendered_saved = None
        self.page_settings_buttons = {}
        self.page_titles = {}
        self.builder_selected = False
        self._guide_job = 0
        self.guide_busy = False
        self.guide_lesson = None
        self.delivery_busy = False
        self.manager = ScreenManager(transition=SoftPageTransition(), pos_hint={"x": 0, "y": 0})
        self.add_widget(self.manager)
        self.pages = {}
        for name in ("library", "search", "results", "crossovers", "settings", "guide"):
            page = Screen(name=name)
            self.pages[name] = page
            self.manager.add_widget(page)
        self.scroll, self.content = self._scrolling_page("results", chart=True, footer=True)
        self.library_scroll, self.library_content = self._scrolling_page("library")
        self.search_scroll, self.search_content = self._scrolling_page("search")
        self.parameter_scroll,self.parameter_content=self.search_scroll,self.search_content
        self.guide_scroll, self.guide_content = self._scrolling_page("guide", chart=True)
        self.settings_scroll, self.settings_content = self._scrolling_page("settings")
        self.full_crossovers_scroll, self.full_crossovers_content = self._scrolling_page("crossovers")
        self.bind(width=self._resize)
        self._resize()
        self.visible_crossovers = 5
        self._table_result = None

        header = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3), padding=(dp(12), 0))
        self.header = header
        header.bind(minimum_height=header.setter("height"))
        if not self.yahoo_enabled:
            self.parameter_content.add_widget(header)
        header.add_widget(WrappedLabel(text="DAILY CLOSING PRICES" if self.yahoo_enabled else "OFFLINE EDUCATIONAL EXAMPLE", color=MUTED,
                                            font_size=sp(11), bold=True))
        self.heading = WrappedLabel(text="Crosspoints", font_size=sp(25), bold=True)
        header.add_widget(self.heading)
        self.introduction = WrappedLabel(text="Find the simple moving average (SMA) that matches a target upward crossing frequency.", color=MUTED)
        header.add_widget(self.introduction)

        self.search_panel = Panel()
        self.search_content.add_widget(self.search_panel)
        self.search_panel.add_widget(WrappedLabel(text="SEARCH SECURITY", color=MUTED, font_size=sp(10)))
        search_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.security_search = EditingField(multiline=False, hint_text="Ticker or company name",
            font_size=sp(14), padding=(dp(10),dp(12)), keyboard_suggestions=False,
            background_normal="", background_active="", background_color=(.12,.17,.23,1),
            foreground_color=TEXT, cursor_color=PRICE_COLOR)
        self.search_submit = LabButton(text="Submit", size_hint_x=None, width=dp(82))
        self.search_submit.bind(on_release=self.submit_security_search)
        search_row.add_widget(self.security_search)
        search_row.add_widget(self.search_submit)
        self.search_panel.add_widget(search_row)
        self.search_status = WrappedLabel(text="Search the example catalogue by ticker or company name.",
                                          color=MUTED, font_size=sp(11))
        self.search_panel.add_widget(self.search_status)
        if self.yahoo_enabled:
            self.search_status.text = "US and Singapore stocks and ETFs. Press Search or Enter to find a company."
        self.search_matches = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.search_matches.bind(minimum_height=self.search_matches.setter("height"))
        self.search_results_scroll = ScrollView(size_hint_y=None, height=0, do_scroll_x=False)
        self.search_results_scroll.add_widget(self.search_matches)
        self.search_matches.bind(height=lambda _,height:setattr(self.search_results_scroll,"height",min(dp(288),height)))
        self.search_panel.add_widget(self.search_results_scroll)

        controls = Panel()
        self.controls = controls
        self.parameter_content.add_widget(controls)
        self.control_grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(12))
        self.control_grid.bind(minimum_height=self.control_grid.setter("height"))
        controls.add_widget(self.control_grid)

        self.field_labels = []

        def field(title, widget):
            cell = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
            cell.bind(minimum_height=cell.setter("height"))
            label = WrappedLabel(text=title, color=MUTED, font_size=sp(10))
            self.field_labels.append(label)
            cell.add_widget(label)
            cell.add_widget(widget)
            self.control_grid.add_widget(cell)
            return cell

        self.counter = SecurityIdentityButton(text=model.dataset.counter, filled=True,
                                              logo_size=dp(24), padding=(dp(8),0))
        self.counter.bind(on_release=lambda _: self.focus_security_search())
        field("SELECTED SECURITY", self.counter)
        self.scenario = choice(model.dataset.scenario, SCENARIOS)
        self.scenario_cell = field("SCENARIO (FICTIONAL)", self.scenario)
        self.control_grid.remove_widget(self.scenario_cell)
        self.custom_toggle = LabButton(text="Custom  +")
        self.custom_toggle.bind(on_release=self.toggle_custom)
        self.custom_panel = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.custom_panel.bind(minimum_height=self.custom_panel.setter("height"))
        self.custom_panel.add_widget(self.scenario_cell)
        if not self.yahoo_enabled:
            controls.add_widget(self.custom_toggle)
        target_row = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        target_row.bind(minimum_height=target_row.setter("height"))
        target_values = tuple(f"{n} / year" for n in TARGET_FREQUENCIES) + (("Custom",) if ALLOW_CUSTOM_TARGET else ())
        self.target = choice(f"{model.target_frequency} / year", target_values)
        target_row.add_widget(self.target)
        if self.yahoo_enabled:
            target_row.add_widget(WrappedLabel(text="1 year = 365 calendar days, including weekends and holidays.",
                                              color=MUTED,font_size=sp(11)))
        self.custom_target = CustomValueField(text="9")
        self.target_row = target_row
        self.target_cell=field("TARGET CROSSINGS", target_row)
        self.optimize_button = LabButton(text="Optimize SMA", primary=True)
        self.optimize_button.bind(on_release=self.on_optimize)
        self.optimize_cell = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(65))
        self.optimize_cell.add_widget(Label())
        self.optimize_cell.add_widget(self.optimize_button)
        self.control_grid.add_widget(self.optimize_cell)
        self.control_grid.remove_widget(self.target_cell)
        self.control_grid.remove_widget(self.optimize_cell)
        self.preference_body=BoxLayout(orientation="vertical",size_hint_y=None,spacing=dp(12))
        self.preference_body.bind(minimum_height=self.preference_body.setter("height"))
        self.preference_body.add_widget(self.target_cell)
        self.preference_body.add_widget(self.optimize_cell)
        self.preference_reveal=PreferenceReveal(self.preference_body)
        controls.add_widget(self.preference_reveal)
        self.status = WrappedLabel(text="Choose a scenario, then press Optimize SMA.", color=MUTED)

        self.card_values = {}
        self.optimal_panel = Panel()
        self.optimal_value = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        self.optimal_value.bind(minimum_height=self.optimal_value.setter("height"))
        self.optimal_caption = WrappedLabel(text="OPTIMAL SMA", color=MUTED, font_size=sp(12))
        self.optimal_value.add_widget(self.optimal_caption)
        self.card_values["period"] = WrappedLabel(text="—", bold=True, font_size=sp(26), color=ACTIVE_COLOR)
        self.line_name_row=BoxLayout(size_hint_y=None,height=dp(48),spacing=dp(6))
        self.card_values["period"].pos_hint={"center_y":.5}
        self.card_values["period"].bind(height=lambda _,height:setattr(self.line_name_row,"height",max(dp(48),height)))
        self.line_name_row.add_widget(self.card_values["period"])
        self.rename_button=IconButton(kind="edit",pos_hint={"center_y":.5})
        self.rename_button.bind(on_release=self.show_rename_line)
        self.color_button=IconButton(kind="palette",pos_hint={"center_y":.5})
        self.color_button.bind(on_release=self.show_color_picker)
        self.optimal_value.add_widget(self.line_name_row)
        self.selected_target_badge=WrappedLabel(text="",font_size=sp(12),color=MUTED)
        self.optimal_value.add_widget(self.selected_target_badge)
        self.named_period_caption=WrappedLabel(text="",color=MUTED,font_size=sp(11))
        self.optimal_value.add_widget(self.named_period_caption)
        self.optimal_panel.add_widget(self.optimal_value)
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.optimal_actions = actions
        self.save_button = LabButton(text="Save", size_hint_x=None, width=dp(76))
        self.hide_button = LabButton(text="Hide SMA", size_hint_x=None, width=dp(88))
        self.change_parameters_button = LabButton(text="Change parameters")
        self.change_parameters_button.font_size = sp(11)
        self.change_parameters_button.bind(size=lambda widget,_:setattr(widget,"text_size",(widget.width-dp(8),None)))
        self.change_parameters_button.bind(on_release=self.show_parameters)
        self.save_button.bind(on_release=self.on_save)
        self.hide_button.bind(on_release=self.on_active_visibility)
        actions.add_widget(self.save_button)
        actions.add_widget(self.hide_button)
        actions.add_widget(self.change_parameters_button)
        self.optimal_panel.add_widget(actions)
        self.content.add_widget(self.optimal_panel)

        plot_panel = Panel()
        self.plot_panel = plot_panel
        self.content.add_widget(plot_panel)
        self.plot_header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.plot_title = SecurityIdentity(security_by_key(model.dataset.counter),
                                           height=dp(44), font_size=sp(15))
        self.plot_title.pos_hint = {"center_y": 0.5}
        self.plot_header.add_widget(self.plot_title)
        self.zoom_out_button = LabButton(text="Zoom out", size_hint_x=None, width=dp(92),
                                         pos_hint={"center_y": 0.5})
        self.zoom_out_button.height = dp(36)
        plot_panel.add_widget(self.plot_header)
        self.chart_change = ChartChangeSummary()
        plot_panel.add_widget(self.chart_change)
        self.timeline_selector = TimelineSelector(values=available_timelines(0))
        plot_panel.add_widget(self.timeline_selector)
        self.plot_subtitle = WrappedLabel(text="", color=MUTED, font_size=sp(12))
        plot_panel.add_widget(self.plot_subtitle)
        self.chart = PriceChart(size_hint_y=None, height=dp(245))
        self.scroll.chart = self.chart
        self.zoom_out_button.bind(on_release=self.chart.reset_zoom)
        self.chart.bind(is_zoomed=self._refresh_chart_header, view_range=self._refresh_chart_header,
                        timeline=self._refresh_chart_header)
        plot_panel.add_widget(self.chart)
        inspection_details = WrappedLabel(text="", color=TEXT, font_size=sp(12))

        def show_inspection_details(_, text):
            inspection_details.text = text
            if text and inspection_details.parent is None:
                plot_panel.add_widget(inspection_details, index=plot_panel.children.index(self.chart))
            elif not text and inspection_details.parent is not None:
                plot_panel.remove_widget(inspection_details)

        self.chart.bind(inspection_overflow=show_inspection_details)
        self.timeline_selector.bind(on_select=lambda _, value: self.chart.set_timeline(value))
        legend_holder = AnchorLayout(size_hint_y=None, height=dp(24))
        self.legend = StackLayout(size_hint=(None, None), spacing=(dp(12), dp(2)))
        self.legend.bind(minimum_height=self.legend.setter("height"))
        self.legend.bind(height=lambda _, height: setattr(legend_holder, "height", height))
        legend_holder.add_widget(self.legend)
        plot_panel.add_widget(legend_holder)

        def center_legend(*_):
            for item in self.legend.children:
                item.max_width=legend_holder.width
            self.legend.width = min(legend_holder.width, sum(child.width for child in self.legend.children)
                                    + dp(12) * max(0, len(self.legend.children) - 1))

        legend_holder.bind(width=center_legend)
        self.legend.bind(children=center_legend)
        self._center_legend = center_legend

        self.cards = GridLayout(cols=2, size_hint_y=None, spacing=dp(10))
        self.card_titles = []
        self.cards.bind(minimum_height=self.cards.setter("height"))
        for key, title in [("target", "TARGET CROSSING FREQUENCY"),
                           ("actual", "ACTUAL CROSSING FREQUENCY")]:
            card = Panel()
            label = WrappedLabel(text=title, color=MUTED, font_size=sp(10))
            self.card_titles.append(label)
            card.add_widget(label)
            value = WrappedLabel(text="—", bold=True, font_size=sp(19), color=ACTIVE_COLOR)
            card.add_widget(value)
            self.card_values[key] = value
            self.cards.add_widget(card)
        self.content.add_widget(self.cards)
        self.saved_panel = Panel()
        self.saved_sheet = SavedLinesSheet(self, self.saved_panel)
        self.optimization_overlay=OptimizationOverlay(self)
        self.landing_saved_panel = Panel()
        self.library_intro = Panel()
        self.library_intro.add_widget(WrappedLabel(text=INTRODUCTION, bold=True, font_size=sp(20)))
        self.library_intro.add_widget(WrappedLabel(text="See how recovery signals and false crossings appear on "
            + ("actual daily prices." if self.yahoo_enabled else "an educational price example."), color=MUTED))
        self.guide_button = LabButton(text="See the guided example")
        self.guide_button.bind(on_release=self.show_guide)
        self.library_intro.add_widget(self.guide_button)
        self.new_analysis_button = LabButton(text="New analysis", primary=True)
        self.new_analysis_button.bind(on_release=self.show_search)
        self.library_archive_button = LabButton(text="Recently unsaved SMAs")
        self.library_archive_button.bind(on_release=self.open_unsaved_history)
        self.table_panel = Panel()
        self.content.add_widget(self.table_panel)
        self.settings_back_button = self._page_heading("settings","Settings" if self.yahoo_enabled else "Notification settings")
        self.crossovers_back_button = self._page_heading("crossovers","All upward crossings")
        self.full_table_panel = Panel()
        self.full_crossovers_content.add_widget(self.full_table_panel)
        if self.yahoo_enabled:
            self._build_api_settings()
        self._build_notification_settings()
        self.library_settings_button = self._page_heading("library", "My SMA library")
        self.search_back_button = self._page_heading("search", "Choose a security")
        self.parameters_back_button = self.search_back_button
        self.guide_back_button = self._page_heading("guide", "Guided example")
        self._build_guide()
        for editor in self.editors:
            editor.bind(focus=self._editor_focus)
        self._editor_scroll_trigger = Clock.create_trigger(self._scroll_editor, .12)
        self.settings_scroll.bind(size=self.keep_editor_visible)
        self.content.add_widget(WrappedLabel(
            text="Research tool only. Matching a crossing frequency does not establish profitability. "
                 + ("Comparisons use dividend/split-adjusted prices and estimated crossing fills. Fees, taxes and currency movements are excluded. "
                  "Displayed market prices are historical." if self.yahoo_enabled else
                  "Educational example only; 252 trading days represent one trading year."),
            color=MUTED, font_size=sp(11)))

        self.security_search.bind(text=self.on_security_query_edited, on_text_validate=self.submit_security_search)
        self.counter.bind(text=self.on_dataset_change)
        self.scenario.bind(text=self.on_dataset_change)
        self.target.bind(text=self.on_target_change)
        self.custom_target.bind(text=self.on_custom_target)
        self.scroll.bind(width=self._layout_for_width)
        self._layout_for_width()
        self.build_experience()
        self.refresh()
        self._builder_stage(False)
        self.manager.current = "library"
        if self.yahoo_enabled:
            Clock.schedule_once(lambda _: self.check_yahoo_source(), 0)
            Clock.schedule_once(lambda _: self.sync_notification_schedule(), .2)

    def _scrolling_page(self, name, chart=False, footer=False):
        """Each page keeps its own scroll offset; only Results routes plot gestures."""
        column = BoxLayout(orientation="vertical")
        self.pages[name].add_widget(column)
        anchor = AnchorLayout(anchor_x="center", anchor_y="top")
        column.add_widget(anchor)
        scroll = (ChartScrollView if chart else ScrollView)(do_scroll_x=False,
                    bar_width=dp(3), size_hint=(None, 1))
        anchor.add_widget(scroll)
        content = BoxLayout(orientation="vertical", size_hint_y=None,
                            spacing=dp(14), padding=dp(16))
        with content.canvas.before:
            Color(*BG)
            background = Rectangle(pos=content.pos,size=content.size)
        def paint_content(*_):
            background.pos, background.size = content.pos, content.size
        content.bind(pos=paint_content,size=paint_content)
        content.bind(minimum_height=content.setter("height"))
        scroll.add_widget(content)
        if footer:
            self.results_footer = BoxLayout(orientation="vertical",size_hint_y=None,
                                            spacing=dp(4),padding=(dp(16),dp(6)))
            self.results_footer.bind(minimum_height=self.results_footer.setter("height"))
            bar = BoxLayout(size_hint_y=None,height=dp(44),spacing=dp(8))
            self.saved_menu_label = LabButton(text="Saved lines", halign="left")
            self.saved_menu_label.bind(on_release=self.toggle_saved_sheet)
            bar.add_widget(self.saved_menu_label)
            self.settings_button = IconButton(kind="settings")
            self.page_settings_buttons["results"] = self.settings_button
            self.settings_button.bind(on_release=self.show_settings)
            # Settings is reached through the persistent tab bar.
            self.results_footer.add_widget(bar)
            self.results_feedback = WrappedLabel(text="",color=MUTED,font_size=sp(11))
            # Fixed top toolbar; no bottom tab bar in the library-first flow.
            self.results_toolbar = self.results_footer
            self.new_security_button = IconButton(kind="search_add")
            self.new_security_button.bind(on_release=self.show_search)
            bar.add_widget(self.new_security_button,index=len(bar.children))
            column.add_widget(self.results_toolbar,index=len(column.children))
        return scroll, content

    def _page_heading(self, page_name, title):
        # Keep Back reachable even at the bottom of a long event list/settings.
        row = BoxLayout(size_hint_y=None,height=dp(56),spacing=dp(8),padding=(dp(16),dp(6)))
        button = IconButton(kind="back")
        button.bind(on_release=self.go_back)
        if page_name != "library":
            row.add_widget(button)
        heading=WrappedLabel(text=title,bold=True,font_size=sp(18),pos_hint={"center_y":.5})
        self.page_titles[page_name]=heading
        row.add_widget(heading)
        settings = IconButton(kind="settings")
        settings.bind(on_release=self.show_settings)
        # Settings is reached through the persistent tab bar.
        self.page_settings_buttons[page_name] = settings
        column = self.pages[page_name].children[0]
        column.add_widget(row,index=len(column.children))
        return settings if page_name=="library" else button

    def _resize(self, *_):
        for scroll in (self.scroll,self.parameter_scroll,self.library_scroll,self.search_scroll,
                       self.guide_scroll,self.settings_scroll,self.full_crossovers_scroll):
            scroll.width = min(self.width, dp(1000))

    def show_library(self, *_):
        self._navigate("library")
        self._refresh_saved()
        self._reset_scroll(self.library_scroll)

    def show_search(self, *_,reset=True):
        self._navigate("search")
        self._builder_stage(False)
        if reset:
            self.security_search.text=""
        self._reset_scroll(self.search_scroll)

    def _builder_stage(self,selected,animate=False):
        self.builder_selected=selected
        self.page_titles["search"].text="Set your preference" if selected else "Find a security"
        if selected and self.controls.parent is None:
            self.search_content.add_widget(self.controls)
        elif not selected and self.controls.parent is not None:
            self.search_content.remove_widget(self.controls)
        self.preference_reveal.show(selected,animate=animate)

    @staticmethod
    def _reset_scroll(scroll):
        effect = scroll.effect_y
        if effect is not None:
            effect.velocity = 0
            effect.is_manual = False
            effect.trigger_velocity_update.cancel()
        scroll.scroll_y = 1
        if effect is not None:
            effect.value = effect.max

    def toggle_custom(self, *_):
        if self.custom_panel.parent is None:
            self.controls.add_widget(self.custom_panel)
            self.custom_toggle.text = "Custom  −"
        else:
            self.controls.remove_widget(self.custom_panel)
            self.custom_toggle.text = "Custom  +"

    def show_parameters(self, *_):
        if self.yahoo_enabled and not self.model.dataset.prices:
            self.show_search()
            return
        self._navigate("search")
        self._show_selected_security(self.model.security(self.model.dataset.counter))
        self._builder_stage(True)
        self._refresh_saved()
        # Stop residual momentum from a previous visit before restoring the top.
        # A resized/expanded saved library can otherwise move the search offscreen.
        effect = self.parameter_scroll.effect_y
        if effect is not None:
            effect.velocity = 0
            effect.is_manual = False
            effect.trigger_velocity_update.cancel()
        self.parameter_scroll.scroll_y = 1
        if effect is not None:
            effect.value = effect.max

    def show_results(self, *_):
        self._navigate("results")

    def show_settings(self, *_):
        self._navigate("settings")
        self.sync_notification_schedule()

    def _navigate(self, name):
        self.manager.transition.direction="right" if name in self._page_stack else "left"
        self._before_navigation(name)
        self.finish_editing()
        self.saved_sheet.dismiss(animate=False)
        if name == "results":
            self._page_stack = (["library","results"] if self._result_origin == "library"
                                else ["library","search","results"])
        elif name in self._page_stack:
            self._page_stack = self._page_stack[:self._page_stack.index(name)+1]
        else:
            self._page_stack.append(name)
        self.manager.current = name

    def _before_navigation(self, destination):
        """Back/Library must not be undone by an asynchronous completion."""
        if getattr(self,'guide_active',False) and destination not in ('guide','results','crossovers') and not (
                destination=='search' and self._guide_configuring):
            self.finish_guide(navigate=False)
        self._close_selectors(animate=False)
        for child in list(self.children):
            if isinstance(child,BottomSheet):
                child.dismiss(animate=False)
        current = self.manager.current
        if current == "search" and destination != "search":
            pending = self.search_busy or self.history_loading
            self._search_token += 1
            self._history_token += 1
            self.search_busy = self.history_loading = False
            self.search_submit.disabled = False
            self._set_busy(self.busy)
            if pending:
                self.search_status.text = "Selection cancelled. Submit or select a match again to retry."
        if current == "search" and destination != "search" and self.busy:
            self._job += 1
            self._cancel_optimization.set()
            self._set_busy(False)
        if current == "guide" and destination != "guide":
            self._guide_job += 1
            self.guide_busy = False

    def go_back(self, *_):
        if getattr(self,'guide_active',False) and self.manager.current!='crossovers':
            self.finish_guide();return
        self.finish_editing()
        self.saved_sheet.dismiss(animate=False)
        if len(self._page_stack) > 1:
            self._before_navigation(self._page_stack[-2])
            self._page_stack.pop()
            self.manager.transition.direction="right"
            self.manager.current = self._page_stack[-1]
            if self.manager.current in ("search","library"):
                self._refresh_saved()

    @property
    def editors(self):
        return (self.security_search, self.custom_target, self.alert_session, self.guide_backtest_years) + tuple(getattr(self,name) for name in ("backtest_years","rename_editor","contact_editor","welcome_editor","history_from","history_to") if hasattr(self,name))

    def finish_editing(self):
        for editor in self.editors:
            editor.focus = False

    def handle_back(self):
        """Consume overlays/editing first, then pages; only Library may exit."""
        if self.busy:
            self.cancel_optimization()
            return True
        if self._close_selectors():
            return True
        for name in ("price_history_sheet","history_save_sheet","rename_popup","color_popup","history_popup", "validation_popup", "backtest_help_popup", "api_log_popup", "clear_data_popup"):
            popup = getattr(self, name, None)
            if popup is not None and (popup._is_open or isinstance(popup,BottomSheet) and popup.parent is not None):
                popup.dismiss()
                return True
        if self.saved_sheet.is_open:
            self.saved_sheet.dismiss()
            return True
        if any(editor.focus for editor in self.editors):
            self.finish_editing()
            return True
        welcome=getattr(self,'welcome_popup',None)
        if welcome is not None and welcome._is_open:
            self.welcome_skip.dispatch('on_release')
            return True
        if len(self._page_stack) > 1:
            self.go_back()
            return True
        return False

    def _close_selectors(self,animate=True):
        opened=False
        for widget in self.walk():
            if isinstance(widget,RoundedSelector) and widget.is_open:
                widget._dropdown.dismiss(animate=animate)
                opened=True
        return opened

    def cancel_optimization(self):
        self._job+=1
        self._cancel_optimization.set()
        self._set_busy(False)
        if getattr(self,'guide_active',False):
            self.refresh();self.show_results();return
        self.show_parameters()
        self.search_status.text="Optimization cancelled. Adjust the target and try again."

    def _editor_focus(self, editor, focused):
        self.layout_tabs()
        if focused:
            self.keep_editor_visible()

    def keep_editor_visible(self, *_):
        trigger = getattr(self, "_editor_scroll_trigger", None)
        if trigger is not None:
            trigger()

    def _scroll_editor(self, *_):
        for editor in self.editors:
            if editor.focus:
                if editor is getattr(self,"rename_editor",None):
                    self._position_rename_popup()
                    return
                if editor is getattr(self,'welcome_editor',None):
                    popup=getattr(self,'welcome_popup',None)
                    if popup is not None and popup._is_open:
                        self.welcome_scroll.scroll_to(editor,padding=dp(20),animate=False)
                    return
                if editor in (getattr(self,'history_from',None),getattr(self,'history_to',None)):
                    sheet=getattr(self,'price_history_sheet',None)
                    if sheet is not None and sheet.parent is not None:sheet.scroll.scroll_to(editor,padding=dp(20),animate=False)
                    return
                scroll = (self.search_scroll if editor is self.security_search else
                          self.parameter_scroll if editor is self.custom_target else
                          self.guide_scroll if editor is self.guide_backtest_years else
                          self.scroll if editor is getattr(self, "backtest_years", None) else self.settings_scroll)
                scroll.scroll_to(editor, padding=dp(20), animate=False)
                break

    def toggle_saved_sheet(self, *_):
        if self.saved_sheet.is_open:
            self.saved_sheet.dismiss()
        else:
            self.saved_sheet.open()

    def _paint_background(self, *_):
        self._background.pos, self._background.size = self.pos, self.size

    def _layout_for_width(self, *_):
        """Stack narrow-phone controls so a logo leaves room for a whole name word."""
        wide = self.scroll.width >= dp(760)
        self.control_grid.cols = 1
        for content in (self.content,self.parameter_content,self.library_content,self.search_content,
                        self.guide_content,self.settings_content,self.full_crossovers_content):
            content.padding = (dp(26), dp(28)) if wide else (dp(16), dp(16))
        self.header.padding = (dp(20 if wide else 12), 0)
        self.heading.font_size = sp(32 if wide else 25)
        self.introduction.font_size = sp(16 if wide else 13)
        for label in self.field_labels:
            label.font_size = sp(12 if wide else 10)
        for widget in (self.counter, self.scenario, self.target, self.optimize_button,
                       self.save_button, self.hide_button):
            widget.font_size = sp(16 if wide else 13)
            widget.height = dp(52 if wide else 44)
        self.optimize_cell.height = dp(78 if wide else 65)
        self.save_button.width = dp(76)
        self.hide_button.width = dp(88)
        self.change_parameters_button.font_size = sp(13 if wide else 11)
        self.optimal_actions.height = dp(52 if wide else 44)
        self.optimal_caption.font_size = sp(14 if wide else 12)
        self.card_values["period"].font_size = sp(30 if wide else 26)
        for key in ("target", "actual"):
            self.card_values[key].font_size = sp(24 if wide else 19)
        for label in self.card_titles:
            label.font_size = sp(12 if wide else 10)
        self.plot_title.font_size = sp(18 if wide else 15)
        self.plot_subtitle.font_size = sp(13 if wide else 11)
        for panel in (self.controls, self.optimal_panel, self.chart.parent):
            panel.padding = dp(20 if wide else 14)
        side_by_side = self.scroll.width >= dp(620)
        self.optimal_panel.orientation = "vertical"
        self.optimal_value.size_hint_x = 1
        self.optimal_actions.size_hint_x = 1
        self.optimal_actions.pos_hint = {"center_y": 0.5}
        # BoxLayout.minimum_height adds vertically only in vertical orientation.
        self.chart.height = dp(max(245, min(320, self.scroll.width * 0.33)))

    def message(self, text, error=False, quiet=False):
        text = display_text(text)
        self.status.text = text
        self.status.color = ERROR if error else MUTED
        self.results_feedback.text = text
        self.results_feedback.color = ERROR if error else MUTED
        if quiet and self.results_feedback.parent is not None:
            self.results_footer.remove_widget(self.results_feedback)
        elif not quiet and self.manager.current == "results" and self.results_feedback.parent is None:
            self.results_footer.add_widget(self.results_feedback, index=0)
        if quiet and self.status.parent is not None:
            self.controls.remove_widget(self.status)
        elif not quiet and self.status.parent is None:
            self.controls.add_widget(self.status)

    def focus_security_search(self):
        self.show_search(reset=False)
        self.security_search.focus = True
        self.security_search.select_all()
        self.search_scroll.scroll_to(self.search_panel, animate=False)

    def _clear_security_matches(self):
        if getattr(self, "search_error_card", None) is not None and self.search_error_card.parent is not None:
            self.search_error_card.parent.remove_widget(self.search_error_card)
        self.search_results = ()
        self.security_match_buttons = []
        self.search_matches.clear_widgets()
        if hasattr(self, "refresh_recent"):
            self.refresh_recent()

    def on_security_query_edited(self, *_):
        if self._syncing_search:
            return
        # Editing invalidates old responses but never starts a provider request.
        self._search_token += 1
        self._history_token += 1
        self.search_busy = self.history_loading = False
        self.search_submit.disabled = False
        self._clear_security_matches()
        self._builder_stage(False)
        self.search_status.text = ("Press Enter or Submit to search." if self.yahoo_enabled else
                                   "Press Enter or Submit to search the examples.")
        self._set_busy(self.busy)

    def submit_security_search(self, *_, force=False):
        if getattr(self,'guide_active',False):self.finish_guide(navigate=False)
        if self.manager.current != "search":
            self.show_search(reset=False)
        try:
            query = normalize_query(self.security_search.text)
        except ValueError as error:
            self.search_status.text = str(error)
            return
        if not query:
            self.search_status.text = "Enter a ticker or company name, then press Enter or Submit."
            return
        if self.search_busy and query == self._submitted_query:
            return
        self.security_search.focus = False
        self._search_token += 1
        token = self._search_token
        self._submitted_query = query
        self.search_busy = True
        self.search_submit.disabled = True
        self._clear_security_matches()
        self.search_status.text = "Searching securities…" if self.yahoo_enabled else "Searching preview securities…"
        self.search_status.color = MUTED
        future = (self.market_executor.submit(self.model.data_provider.search, query, force=force)
                  if self.yahoo_enabled else self.market_executor.submit(self.model.data_provider.search, query))
        future.add_done_callback(lambda done: Clock.schedule_once(lambda _: self._security_search_complete(done, token), 0))

    def _security_search_complete(self, future, token):
        if self.closed or token != self._search_token:
            return
        self.search_busy = False
        self.search_submit.disabled = False
        try:
            matches = tuple(future.result())
            self.search_results = matches
            saved = {line.counter for line in self.model.library_lines()}
            for security in matches:
                known = security.key in saved
                button = SecurityMatchButton(security, action="Open  ›" if known else "Analyse  ›",
                                             badge="SAVED" if known else "")
                button.disabled = self.busy
                button.bind(on_release=lambda _, item=security: self.select_security_match(item))
                self.security_match_buttons.append(button)
                self.search_matches.add_widget(button)
            if hasattr(self, "refresh_recent"):
                self.refresh_recent()
            self.search_status.text = ((f"{len(matches)} {'match' if len(matches) == 1 else 'matches'} for \"{self._submitted_query}\". Select one to load daily price history."
                                       if matches else "No US/SG stock or ETF matches. Try the ticker (e.g. AAPL or D05.SI), or refresh results.")
                                      if self.yahoo_enabled else
                                      (f"{len(matches)} preview matches. Select one to load example history."
                                       if matches else "No preview matches. Try a partial ticker or company name, such as Apple or DBS."))
        except Exception as error:
            self._clear_security_matches()
            self.search_status.text = (display_text(error) if self.yahoo_enabled and isinstance(error, RuntimeError)
                                       else "Search could not be completed. Press Submit to try again.")
            self.search_status.color = ERROR
            if hasattr(self, "show_search_error"):
                self.show_search_error(self.search_status.text)
        self._update_api_status()

    def select_security_match(self, security):
        if self.busy or security not in self.search_results:
            return
        if self.history_loading and self._pending_security_key == security.key:
            return
        self.security_search.focus = False
        self._history_token += 1
        token = self._history_token
        if getattr(self, "search_error_card", None) and self.search_error_card.parent:
            self.search_error_card.parent.remove_widget(self.search_error_card)
        self._pending_security_key = security.key
        self.history_loading = True
        scenario = self.model.data_provider.scenario if self.yahoo_enabled else self.scenario.text
        self._set_busy(False)
        self.search_status.text = (f"Loading all available daily history for {security.ticker}…"
                                   if self.yahoo_enabled else f"Loading example history for {security.ticker}…")
        self.search_status.color = MUTED
        future = self.market_executor.submit(self.model.data_provider.historical_data, security, scenario)
        future.add_done_callback(lambda done: Clock.schedule_once(
            lambda _: self._security_history_complete(done, token, security, scenario), 0))

    def _security_history_complete(self, future, token, security, scenario):
        if self.closed or token != self._history_token:
            return
        self.history_loading = False
        self._set_busy(False)
        try:
            dataset = future.result()
            if dataset.counter != security.key or dataset.scenario != scenario or len(dataset.prices) < 4:
                raise ValueError("History does not match the selected security.")
            self.model.apply_dataset(dataset)
            if hasattr(self, "remember_recent"):
                self.remember_recent(security.key)
            self._job += 1
            self._syncing_controls = True
            try:
                self.counter.text = security.key
                self.scenario.values = (dataset.scenario,) if self.yahoo_enabled else SCENARIOS
                self.scenario.text = dataset.scenario
            finally:
                self._syncing_controls = False
            self._show_selected_security(security)
            self.refresh()
            self._builder_stage(True,animate=True)
            warning = getattr(self.model.data_provider, "last_warning", "")
            self.message(warning or ("History ready. Press Optimize SMA; MAX includes all downloaded history."
                                    if self.yahoo_enabled else "Example history loaded. Press Optimize SMA to calculate a result."),
                         error=bool(warning), quiet=not warning)
        except Exception as error:
            self.search_status.text = (display_text(error) if self.yahoo_enabled and isinstance(error, RuntimeError) else
                                      "Could not load history. Your previous security is unchanged; select a match to retry.")
            self.search_status.color = ERROR
            self.show_search_error(self.search_status.text, security)
        self._update_api_status()

    def _show_selected_security(self, security):
        self._search_token += 1
        self.search_busy = False
        self.search_submit.disabled = False
        self._syncing_search = True
        try:
            self.security_search.text = security.ticker
        finally:
            self._syncing_search = False
        self._clear_security_matches()
        self.search_status.text = (f"Selected {security.ticker} · {security.name}. Daily history ready."
                                   if security.provider == "yahoo" else
                                   f"Selected {security.ticker} · {security.name}. Example history ready.")

    def on_dataset_change(self, *_):
        if self._syncing_controls:
            return
        self._job += 1
        self._cancel_optimization.set()
        self._set_busy(False)
        self._history_token += 1
        self.history_loading = False
        try:
            self.model.select_dataset(self.counter.text, self.scenario.text)
            self._show_selected_security(security_by_key(self.counter.text))
            self.message("Example changed. Press Optimize SMA to calculate a new result.")
            self.refresh()
        except (ValueError, sqlite3.Error, OSError) as error:
            self.message(f"Could not load example: {error}", True)

    def _read_target(self):
        self.model.set_target(self.custom_target.text if self.target.text == "Custom" else self.target.text.split(" / ")[0])

    def on_target_change(self, *_):
        if self.target.text == "Custom" and self.custom_target.parent is None:
            self.target_row.add_widget(self.custom_target)
        elif self.target.text != "Custom" and self.custom_target.parent is not None:
            self.target_row.remove_widget(self.custom_target)
        if not self._syncing_controls:
            self._target_edited()

    def on_custom_target(self, *_):
        if self.target.text == "Custom" and not self._syncing_controls:
            self._target_edited()

    def _target_edited(self):
        self._job += 1
        self._cancel_optimization.set()
        self._set_busy(False)
        self.model.viewing_saved = False
        # Never leave stale statistics visible for a newly entered target.
        self.model.result = None
        try:
            self._read_target()
            self.message("Target changed. Press Optimize SMA to update the line.")
        except ValueError as error:
            self.message(str(error), True)
        self.refresh()

    def _set_busy(self, busy):
        self.busy = busy
        self.optimize_button.text = "Calculating…" if busy else f"Find best SMA for {self.model.target_frequency} signals / year"
        self.optimize_button.text_size = (self.optimize_button.width-dp(16), None)
        for widget in [self.optimize_button, self.counter, self.scenario, self.target, self.custom_target]:
            widget.disabled = busy or self.history_loading
        if self.yahoo_enabled and not self.model.dataset.prices:
            self.optimize_button.disabled = True
        for button in self.security_match_buttons:
            button.disabled = busy
        self.save_button.disabled = busy or self.model.result is None or self.model.history_stale
        self.hide_button.disabled = busy or self.model.result is None
        if hasattr(self,"refresh_detail_frequency"):
            self.refresh_detail_frequency()
        if hasattr(self,"optimization_overlay"):
            if busy:
                self.optimization_overlay.show(self.model.target_frequency)
            else:
                self.optimization_overlay.dismiss()

    def on_optimize(self, *_):
        if self.busy or self.history_loading:
            return
        if self.yahoo_enabled and not self.model.dataset.prices:
            self.show_search()
            self.search_status.text = "Choose a real company and load its daily history before optimizing."
            return
        if not getattr(self, "_optimize_in_place", False):
            self.show_parameters()
            self._result_origin = "parameters"
        try:
            self._read_target()
        except ValueError as error:
            self.message(str(error), True)
            return
        if self.model.reuse_result():
            self._job += 1
            self.refresh()
            self.show_results()
            self.scroll.scroll_y = 1
            self.message("Saved or cached SMA loaded.",quiet=True)
            return
        self._job += 1
        token = self._job
        self._set_busy(True)
        self.message("Calculating all candidate periods across the selected history…" if self.model.history_start else "Calculating all candidate periods across the full history…")
        self._cancel_optimization.set()
        self._cancel_optimization = Event()
        scope=dict(history_start=self.model.history_start,history_end=self.model.history_end)
        if self.model.history_start:
            future=self.executor.submit(optimize_history,self.model.dataset.prices,self.model.target_frequency,
                dates=self.model.dataset.dates,simulated=getattr(self.model.dataset,'is_simulated',True),cancel=self._cancel_optimization,**scope)
        else:
            future=self.executor.submit(optimize_sma,self.model.dataset.prices,self.model.target_frequency,
                dates=None if getattr(self.model.dataset,'is_simulated',True) else self.model.dataset.dates,cancel=self._cancel_optimization)
        future.add_done_callback(lambda completed: Clock.schedule_once(
            lambda _dt: self._complete(completed, token), 0))

    def _complete(self, future, token):
        if self.closed:
            return
        if token != self._job:
            return
        self._set_busy(False)
        try:
            result = future.result()
            self.model.remember_result(result)
            self.model.apply_result(result)
            self.refresh()
            self.show_results()
            self.scroll.scroll_y = 1
            self.message("Optimization complete. Upward crossings are marked with outlined plus signs.", quiet=True)
        except (ValueError, sqlite3.Error, OSError) as error:
            self.message(f"Unable to optimize: {error}", True)
        except Exception:
            logging.exception("Unexpected optimization failure")
            self.message("Calculation failed unexpectedly. Try another security; details are in the log.", True)

    def on_save(self, *_):
        if getattr(self,'guide_active',False):return
        if self.busy or self.history_loading or not self.model.result or self.model.history_stale:
            return
        try:
            if self.model.editing_line_id and not self.model.current_saved_line():
                self.confirm_history_save();return
            previous = self.model.current_saved_line()
            saved = self.model.toggle_current_saved()
            if not saved:
                self.offer_undo(previous)
            self._finish_line_save(new_line=saved)
        except (ValueError, sqlite3.Error, OSError) as error:
            self.message(f"Could not save line: {error}. Check local storage permissions.", True)

    def _finish_line_save(self, new_line):
        if new_line:
            self.expanded_saved_securities.add(self.model.dataset.counter)
        self.refresh()
        if new_line:
            self.message("SMA line saved on this device.")
            self.saved_sheet.open()
        self.sync_notification_schedule()

    def on_active_visibility(self, *_):
        self.model.active_visible = not self.model.active_visible
        self.refresh()

    def on_saved_visibility(self, line, *_):
        try:
            current = line.visible
            active = (self.model.result is not None and line.period == self.model.result.period
                      and (line.history_start, line.history_end) ==
                          (self.model.result.history_start, self.model.result.history_end)
                      and (line.counter, line.scenario) == (self.model.dataset.counter, self.model.dataset.scenario))
            if active:
                current = self.model.active_visible
            visible = not current
            self.model.store.set_visible(line.id, visible)
            if active:
                self.model.active_visible = visible
            self.refresh()
        except (sqlite3.Error, OSError) as error:
            self.message(f"Could not change saved line: {error}", True)

    def on_delete(self, line, *_):
        try:
            self.model.store.delete(line.id)
            self.offer_undo(line)
            if self.model.editing_line_id==line.id:self.model.editing_line_id=None
            self.refresh()
            self.sync_notification_schedule()
            return True
        except (sqlite3.Error, OSError) as error:
            self.message(f"Could not remove saved line: {error}", True)
            return False

    def on_view_saved(self, line, *_):
        if self.manager.current != "results":
            self._result_origin = "library" if self.manager.current == "library" else "parameters"
        if self.busy:
            return
        if line.counter.startswith("YAHOO:") and self.yahoo_enabled:
            self._job += 1
            self._history_token += 1
            token = self._history_token
            # Cached View should open even while the startup network probe is pending.
            if self.model.data_provider.cache.history(line.counter)[0]:
                try:
                    cached = self.model.data_provider.cached_data(self.model.security(line.counter))
                    completed = Future()
                    completed.set_result((line, cached, self.model.result_for_dataset(
                        cached, line.period, line.target_frequency, line.history_start, line.history_end)))
                    self._saved_history_complete(completed, token)
                    if not cached.stale:
                        return
                except (ValueError, RuntimeError):
                    pass
            self.history_loading = True
            self._set_busy(False)
            future = self.market_executor.submit(self.model.prepare_saved_line, line.id)
            future.add_done_callback(lambda done: self._on_ui(lambda: self._saved_history_complete(done, token)))
            return
        try:
            self._job += 1
            selected = self.model.view_saved_line(line.id)
            self._syncing_controls = True
            try:
                self.scenario.values = SCENARIOS
                self.counter.text, self.scenario.text = selected.counter, selected.scenario
                self.custom_target.text = str(selected.target_frequency)
                self.target.text = (f"{selected.target_frequency} / year"
                                    if selected.target_frequency in TARGET_FREQUENCIES else "Custom")
            finally:
                self._syncing_controls = False
            self._history_token += 1
            self.history_loading = False
            self._show_selected_security(security_by_key(selected.counter))
            self.refresh()
            self.chart.set_timeline("1Y")
            self.show_results()
            self.scroll.scroll_y = 1
            self.message(f"Viewing {selected.display_name} for {selected.counter} · {selected.scenario}.", quiet=True)
        except (ValueError, sqlite3.Error, OSError) as error:
            self.message(f"Could not open saved SMA: {error}", True)

    def _saved_history_complete(self, future, token):
        if token != self._history_token:
            return
        self.history_loading = False
        self._set_busy(False)
        try:
            prepared = future.result()
            # Revalidate: the user may have unsaved the line during its fetch.
            self.model.store.get_line(prepared[0].id)
            self.model.apply_saved_line(prepared)
            selected = prepared[0]
            self._syncing_controls = True
            try:
                self.counter.text = selected.counter
                self.scenario.values = (selected.scenario,)
                self.scenario.text = selected.scenario
                self.custom_target.text = str(selected.target_frequency)
                self.target.text = (f"{selected.target_frequency} / year"
                                    if selected.target_frequency in TARGET_FREQUENCIES else "Custom")
            finally:
                self._syncing_controls = False
            self._show_selected_security(self.model.security(selected.counter))
            self.refresh()
            self.chart.set_timeline("1Y")
            self.show_results()
            warning = getattr(self.model.data_provider, "last_warning", "")
            self.message(warning or f"Viewing {selected.display_name} · {sma_label(selected.period)}.", bool(warning), quiet=not warning)
        except (ValueError, RuntimeError, sqlite3.Error, OSError) as error:
            self.message(f"Could not open saved SMA: {error}", True)
            self.source_warning.text = display_text(error)
            self._refresh_saved()
        self._update_api_status()

    def refresh(self):
        self.last_alerts = ()
        self.alert_preview.text = "No current preview. Choose a session and press Preview EOD alerts."
        data = self.model.dataset
        live = not getattr(data, "is_simulated", True)
        self.alert_session_label.text = f"Test an end-of-day session (1–{len(data.prices)})"
        if live:
            self.alert_session.text = str(len(data.prices))
        if live and self.scenario_cell.parent is not None:
            self.scenario_cell.parent.remove_widget(self.scenario_cell)
        elif not live and self.scenario_cell.parent is None:
            self.custom_panel.add_widget(self.scenario_cell)
        self.plot_title.set_security(self.model.security(data.counter))
        lines = self.model.plot_lines()
        self.chart.update(data.prices, lines, data.dates, calendar_dates=live,
                          price_label="Adj. close" if live else "EOD")
        self._refresh_chart_header()
        self.legend.clear_widgets()
        close_label = f"adj. close ({data.currency})" if live and data.prices else "adj. close" if live else "example close"
        self.legend_labels = [close_label, "upward crossings"]
        def add_legend(text, color, plus=False, dashed=False):
            item = LegendItem(text, color, plus=plus, dashed=dashed)
            item.bind(width=self._center_legend)
            self.legend.add_widget(item)

        add_legend(close_label, PRICE_COLOR)
        add_legend("upward crossings", MUTED, plus=True)
        for index, line in enumerate(lines):
            label = line.name or sma_label(line.period)
            if line.preview:
                label += " · Preview"
            self.legend_labels.append(label)
            add_legend(label, self.chart.line_color(line, index), dashed=line.preview)
        for key, value in self.model.summary().items():
            if key in self.card_values:
                self.card_values[key].text = value
        saved=self.model.current_saved_line()
        self.selected_target_badge.text=f"Target {self.model.result.target_frequency if self.model.result else self.model.target_frequency}/year"
        self.named_period_caption.text=sma_label(self.model.result.period) if saved and saved.custom_name else ""
        for button in (self.color_button,self.rename_button):
            if saved and button.parent is None:
                self.line_name_row.add_widget(button)
            elif not saved and button.parent is not None:
                self.line_name_row.remove_widget(button)
        self.card_values["period"].color = (saved_color(self.model.result_color_index())
                                             if self.model.result else ACTIVE_COLOR)
        self._set_busy(self.busy)
        self.save_button.selected = self.model.current_saved_line() is not None
        self.optimal_caption.text = ("SAVED SMA" if self.model.viewing_saved else
                                     "SELECTED SMA" if self.model.period_preserved else "OPTIMAL SMA")
        self.hide_button.text = "Hide SMA" if self.model.active_visible else "Show SMA"
        self._refresh_saved()
        self._refresh_table()
        self.refresh_experience()

    def _refresh_chart_header(self, *_):
        if self.chart.is_zoomed:
            if self.zoom_out_button.parent is None:
                self.plot_header.add_widget(self.zoom_out_button)
        elif self.zoom_out_button.parent is not None:
            self.plot_header.remove_widget(self.zoom_out_button)
        data = self.model.dataset
        self.timeline_selector.values = available_timelines(len(data.prices),
                                    data.dates if not getattr(data, "is_simulated", True) else ())
        self.timeline_selector.text = self.chart.timeline
        self.timeline_selector.disabled = not data.prices
        change = visible_price_change(self.chart.prices, self.chart.viewport.bounds)
        self.chart_change.show(change, getattr(data, "currency", ""),
            comparison_period(change, self.chart.dates, self.chart.timeline, self.chart.is_zoomed))
        self.plot_subtitle.text = "Example daily close" if data.prices else ""
        if not getattr(data, "is_simulated", True) and data.prices:
            self.plot_subtitle.text = f"{data.currency} adjusted daily close\nDividends and splits included"

    def _refresh_saved(self):
        library = self.model.library_lines()
        colors = self.model.store.line_color_indices(library)
        data, result = self.model.dataset, self.model.result
        active = (result.period, result.target_frequency, result.history_start, result.history_end) if result else None
        settings = self.model.store.notification_settings()
        delivery = (settings, getattr(self, "delivery_status", None))
        saved_state = (library, colors, delivery, data.counter, data.scenario, len(data.prices), active, self.model.active_visible)
        if saved_state != self._rendered_saved:
            self.saved_rows = self._populate_saved_panel(library, colors, settings)
            self._rendered_saved = saved_state

        cards = watchlist(self.model, library, self._watchlist_prices)
        home_state = (cards, colors, delivery)
        if home_state != self._rendered_home:
            self.landing_saved_rows = self.populate_home(self.landing_saved_panel, cards, colors)
            self._rendered_home = home_state
        for security in self.landing_security_groups:
            self._sync_saved_security(security)

        self.library_state = "populated" if library else "empty"
        widgets = [self.home_summary, self.landing_saved_panel] if library else [self.library_intro]
        if not library:
            count = len(self.model.archive_lines())
            if count:
                self.library_archive_button.text = f"View archive ({count})"
                widgets.insert(0, self.library_archive_button)
        if getattr(self, "undo_line", None):
            if self.undo_line in self.model.archive_lines():
                widgets.insert(0, self.home_undo)
            else:
                self.clear_undo()
        if self.source_warning.text:
            widgets.insert(0, getattr(self, "source_warning_card", self.source_warning))
        if self.library_content.children != widgets[::-1]:
            self.library_content.clear_widgets()
            for widget in widgets:
                self.library_content.add_widget(widget)

    def _populate_saved_panel(self, saved, colors, settings):
        panel = self.saved_panel
        panel.clear_widgets()
        header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        header.add_widget(WrappedLabel(text="02  /  SAVED SMA LINES", font_size=sp(11), bold=True, color=MUTED))
        history = IconButton(kind="history")
        history.bind(on_release=self.open_unsaved_history)
        self.history_button = history
        header.add_widget(history)
        panel.add_widget(header)
        rows = {}
        if not saved:
            panel.add_widget(WrappedLabel(text="No saved SMAs yet. Optimize, then tap the heart.", color=MUTED))
        buttons, groups = {}, {}
        for security in sorted({line.counter for line in saved}):
            entries = [line for line in saved if line.counter == security]
            group = SavedSecurityGroup(expanded=security in self.expanded_saved_securities)
            heading = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
            name = SecurityIdentityButton(text=security, show_ticker=True)
            arrow = IconButton(kind="up" if security in self.expanded_saved_securities else "down")
            for button in (name, arrow):
                button.bind(on_release=lambda _, counter=security: self.toggle_saved_security(counter))
                heading.add_widget(button)
            group.add_widget(heading)
            body = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10),
                             padding=(dp(4),dp(4),dp(4),dp(6)))
            body.bind(minimum_height=body.setter("height"))
            for line in entries:
                rows[line.id] = self._add_saved_row(body, line, colors[line.id], settings)
            reveal=PreferenceReveal(body,detach_when_hidden=True)
            group.add_widget(reveal)
            reveal.show(security in self.expanded_saved_securities)
            panel.add_widget(group)
            buttons[security] = arrow
            groups[security] = dict(group=group, body=body, name=name, reveal=reveal)
        self.saved_security_buttons, self.saved_security_groups = buttons, groups
        return rows

    def toggle_saved_security(self, security):
        if security in self.expanded_saved_securities:
            self.expanded_saved_securities.remove(security)
        else:
            self.expanded_saved_securities.add(security)
        self._sync_saved_security(security, animate=True)

    def _sync_saved_security(self, security, animate=False):
        expanded = security in self.expanded_saved_securities
        for groups, buttons, visible in (
            (self.saved_security_groups, self.saved_security_buttons, self.saved_sheet.is_open),
            (self.landing_security_groups, self.landing_security_buttons, self.manager.current == "library"),
        ):
            entry = groups.get(security)
            if entry is not None and entry["group"].expanded != expanded:
                entry["group"].expanded = expanded
                entry["reveal"].show(expanded, animate=animate and visible)
                buttons[security].kind="up" if expanded else "down"

    def _add_saved_row(self, panel, line, color_index, settings):
        label = f"{line.display_name}" + (f" · {sma_label(line.period)}" if line.custom_name else "") + f" · target {line.target_frequency}/yr"
        if line.history_start:label+=f"\nCalculated from {line.history_label}"
        if len(self.model.dataset.prices) >= 4 and line.period > maximum_sma_period(len(self.model.dataset.prices)):
            label += " · saved previously; outside current search limit"
        title = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(5))
        active = (self.model.result is not None and self.model.result.period == line.period
                  and self.model.result.target_frequency == line.target_frequency
                  and (line.history_start,line.history_end)==(self.model.result.history_start,self.model.result.history_end)
                  and (line.counter, line.scenario) == (self.model.dataset.counter, self.model.dataset.scenario))
        swatch = LegendSymbol(saved_color(color_index))
        title.add_widget(swatch)
        title_label = Button(text=label, color=TEXT, font_size=sp(13), halign="left",
                             background_normal="", background_down="", background_color=(0,0,0,0))
        title_label.bind(width=lambda widget, width: setattr(widget, "text_size", (width, None)))
        title_label.bind(texture_size=lambda _, size: setattr(title, "height", max(dp(44), size[1]+dp(8))))
        title_label.bind(on_release=lambda _: self.on_view_saved(line))
        title.add_widget(title_label)
        edit = LabButton(text="Edit", size_hint_x=None, width=dp(52), pos_hint={"top": 1})
        edit.bind(on_release=lambda _: self.show_rename_line(line=line))
        title.add_widget(edit)
        panel.add_widget(title)
        channels = GridLayout(cols=1, size_hint_y=None, spacing=dp(6))
        channels.bind(minimum_height=channels.setter("height"))
        push = LabButton(text="Push notifications " + ("On" if line.push_enabled else "Off"))
        for button, enabled in ((push, line.push_enabled),):
            button.font_size = sp(11)
            if enabled:
                button.fill = (0.12,0.35,0.32,1)
                button._draw()
            channels.add_widget(button)
        push.bind(on_release=lambda _: self.on_line_alert(line, "phone"))
        panel.add_widget(channels)
        panel.add_widget(WrappedLabel(text=self.line_status(line, settings), color=MUTED, font_size=sp(13)))
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        actions.add_widget(Label())
        view = LabButton(text="View", size_hint_x=None, width=dp(64))
        view.bind(on_release=lambda _: self.on_view_saved(line))
        visible = self.model.active_visible if active else line.visible
        toggle = LabButton(text="Hide" if visible else "Show", size_hint_x=None, width=dp(64))
        toggle.bind(on_release=lambda _: self.on_saved_visibility(line))
        heart = IconButton(kind="heart", selected=True)
        heart.bind(on_release=lambda _: self.on_delete(line))
        for button in (view, toggle, heart):
            actions.add_widget(button)
        panel.add_widget(actions)
        return dict(push=push, edit=edit, view=view, hide=toggle, heart=heart, swatch=swatch, title=title_label)

    def on_line_alert(self, line, channel):
        if channel != "phone":
            return
        if self.yahoo_enabled and platform in ("android","ios") and not line.push_enabled:
            try:
                phone_notifier_class().request_permission(lambda allowed:self._on_ui(
                    lambda:self._apply_line_alert(line.id,True) if allowed else
                    self.message("Notification permission was not granted. Enable it in phone Settings to turn this SMA on.",True)))
            except RuntimeError as error:
                self.message(str(error),True)
            return
        self._apply_line_alert(line.id,not line.push_enabled)

    def _apply_line_alert(self,line_id,enabled):
        try:
            self.model.store.get_line(line_id)
            self.model.store.set_notifications(line_id,"phone",enabled)
            self.refresh()
            self.sync_notification_schedule()
        except (ValueError,sqlite3.Error) as error:
            self.notification_status.text = str(error)
            content = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(10))
            content.add_widget(WrappedLabel(text=str(error)))
            go = LabButton(text="Open notification settings")
            content.add_widget(go)
            self.validation_popup = Popup(title="Notification settings", content=content,
                                          size_hint=(.9,None),height=dp(210))
            go.bind(on_release=lambda _: (self.validation_popup.dismiss(),
                                         self.show_settings()))
            self.validation_popup.open()

    def sync_notification_schedule(self,*_):
        if self.closed or not self.yahoo_enabled or getattr(self,'guide_active',False):
            return
        try:
            from .native_schedule import sync_schedules
            self.notification_status.text=sync_schedules(self.model.store, self.model.data_provider, platform,
                                                          report=self.report_delivery)
            permission_key=f"{platform}_notification_permission_asked_v1"
            if platform in ("android","ios") and not self.model.data_provider.cache.preference(permission_key,False):
                from .daily_notifications import enabled_lines
                if enabled_lines(self.model.store,self.model.data_provider):
                    # Existing enabled preferences need the same OS consent as
                    # a newly enabled line. Ask once; explicit On/Test can retry.
                    self.model.data_provider.cache.set_preference(permission_key,True)
                    phone_notifier_class().request_permission(lambda allowed:self._on_ui(self.sync_notification_schedule))
        except Exception as error:
            self.report_delivery("Check schedule in Settings")
            logging.exception("Native daily schedule could not be configured")
            self.notification_status.text="Daily scheduling could not be configured. Reopen Settings and share the request log."
            self.model.data_provider.cache.operation("notification-scheduler",platform,"failed",
                f"Schedule configuration failed; {type(error).__name__}. No private exception text recorded.")

    def resume_cached_prices(self):
        """Show a completed native refresh on return, with no extra API call."""
        if not self.yahoo_enabled or self.closed or self.busy or self.history_loading:
            return
        current=self.model.dataset
        if not current.prices:
            return
        try:
            _,_,revision=self.model.data_provider.cache.history(current.counter)
            if revision==current.revision:
                return
            data=self.model.data_provider.cached_data(self.model.security(current.counter))
            result=self.model.result
            was_saved=self.model.viewing_saved
            was_visible=self.model.active_visible
            prepared=self.model.result_for_dataset(data,result.period,result.target_frequency,result.history_start,result.history_end) if result else None
            self.model.apply_dataset(data)
            if prepared:
                self.model.apply_result(prepared)
                self.model.viewing_saved=was_saved
                self.model.period_preserved=True
            self.model.active_visible=was_visible
            self.refresh()
        except (RuntimeError,ValueError,sqlite3.Error,OSError) as error:
            self.message(f"Could not open the refreshed cache: {error}",True)

    def clear_undo(self, *_):
        self.undo_line = None
        for button in (getattr(self, 'result_undo', None), getattr(self, 'home_undo', None)):
            if button and button.parent:
                button.parent.remove_widget(button)
        if getattr(self, '_undo_timeout', None):
            self._undo_timeout.cancel()
            self._undo_timeout = None

    def offer_undo(self, line):
        self.clear_undo()
        archive = self.model.archive_lines()
        if not archive or not line:
            return
        entry = archive[0]
        if (entry.counter, entry.scenario, entry.period, entry.target_frequency, entry.history_start, entry.history_end) != (
                line.counter, line.scenario, line.period, line.target_frequency, line.history_start, line.history_end):
            return
        self.undo_line = entry
        def button():
            action = LabButton(text=f"Undo archive · {entry.display_name}", shorten=True, shorten_from="right")
            action.bind(width=lambda widget, w: setattr(widget, "text_size", (w-dp(12), None)))
            action.bind(on_release=lambda *_: self.restore_unsaved(entry, undo=True))
            return action
        self.home_undo, self.result_undo = button(), button()
        self.results_toolbar.add_widget(self.result_undo)
        self._undo_timeout = Clock.schedule_once(self.clear_undo, 10)

    def open_unsaved_history(self, *_):
        content = BoxLayout(orientation="vertical", spacing=dp(10),padding=dp(10))
        content.add_widget(WrappedLabel(text="Last 10 unsaved lines · all counters/scenarios. Older entries are discarded.",color=MUTED))
        scroll = ScrollView(do_scroll_x=False)
        entries = BoxLayout(orientation="vertical",size_hint_y=None,spacing=dp(10))
        entries.bind(minimum_height=entries.setter("height"))
        self.history_restore_buttons = {}
        self.history_identities = {}
        for line in self.model.archive_lines():
            entry = SavedSecurityGroup()
            identity = SecurityIdentity(security_by_key(line.counter), logo_size=dp(20),
                                         height=dp(32), font_size=sp(12))
            entry.add_widget(identity)
            entry.add_widget(WrappedLabel(text=f"{line.display_name}" + (f" · {sma_label(line.period)}" if line.custom_name else "") + f" · target {line.target_frequency}/yr",
                                           color=MUTED, font_size=sp(12)))
            if line.history_start:entry.add_widget(WrappedLabel(text='Calculated from '+line.history_label,color=MUTED,font_size=sp(12)))
            restore = LabButton(text="Restore saved line")
            restore.bind(on_release=lambda _, entry=line: self.restore_unsaved(entry))
            entry.add_widget(restore)
            entries.add_widget(entry)
            self.history_restore_buttons[line.id] = restore
            self.history_identities[line.id] = identity
        if not self.history_restore_buttons:
            entries.add_widget(WrappedLabel(text="No unsaved lines yet. Only lines you saved and then unsaved appear here."))
        scroll.add_widget(entries)
        content.add_widget(scroll)
        self.history_status = WrappedLabel(text="",color=ERROR,font_size=sp(11))
        content.add_widget(self.history_status)
        close = LabButton(text="Close")
        content.add_widget(close)
        self.history_popup = BottomSheet(self,content,title="Recently unsaved SMA lines",height_ratio=.8)
        close.bind(on_release=self.history_popup.dismiss)
        self.history_popup.open()

    def restore_unsaved(self, line, undo=False):
        try:
            self.model.store.restore(line.id)
            if not undo:
                self.history_popup.dismiss()
            self.clear_undo()
            self.refresh()
            self.sync_notification_schedule()
            self.message(f"Restored {line.display_name} for {line.counter} · {line.scenario}.")
        except (ValueError,sqlite3.Error) as error:
            if undo:
                self.message(str(error), True)
            else:
                self.history_status.text = str(error)

    def _build_notification_settings(self):
        self.settings_panel = Panel()
        self.settings_content.add_widget(self.settings_panel)
        self.settings_panel.add_widget(WrappedLabel(text="04  /  NOTIFICATION SETTINGS",bold=True,color=MUTED,font_size=sp(11)))
        self.settings_panel.add_widget(WrappedLabel(
            text=("Only saved SMAs with notifications switched on are checked. Closing checks: US Tuesday–Saturday 6:30am; "
                  "SGX Monday–Friday 6:30pm. Opening reminders: US Monday–Friday 9:30pm; SGX Monday–Friday 9am. "
                  "All times are Singapore time, including US daylight-saving changes. New saved SMAs and all three signal types default to On. "
                  + ("iOS chooses when to run background checks and may skip them. Enable Background App Refresh in iPhone Settings."
                   if platform=="ios" else "Android may delay checks while sleeping. Closing refreshes need internet; opening reminders use cached data.")
                  if self.yahoo_enabled else
                  "SIMULATED DATA · Manual EOD tests. Preview sends nothing; Send enabled alerts posts phone notifications."),
            color=MUTED,font_size=sp(11)))
        settings = self.model.store.notification_settings()
        self.notification_switches = {}
        descriptions = {
            "buy": ("Buy signal: Upward crossing detected", "Triggers an alert when the end-of-day price crosses above a SMA."),
            "monitor": ("Impending buy signal (End of trading)", "After closing, alerts when the adjusted close is strictly below a saved SMA."),
            "monitor_start": ("Impending buy signal (Start of trading)",
                "At the scheduled opening reminder, alerts when a saved SMA is strictly below the last adjusted closing price. Uses closing data only; monitor live prices online."),
        }
        for channel, icon, title in (("phone","phone","Phone notifications"),):
            heading = BoxLayout(size_hint_y=None,height=dp(28),spacing=dp(6))
            heading.add_widget(IconSymbol(icon))
            heading.add_widget(WrappedLabel(text=title,bold=True))
            self.settings_panel.add_widget(heading)
            self.settings_panel.add_widget(WrappedLabel(text="Master switches for all saved lines. Choose types for each line in Alerts.",
                                                        color=MUTED,font_size=sp(11)))
            for kind in ("buy","monitor","monitor_start"):
                key = f"{channel}_{kind}"
                row = BoxLayout(size_hint_y=None,spacing=dp(8))
                row.bind(minimum_height=row.setter("height"))
                words = BoxLayout(orientation="vertical",size_hint_y=None,spacing=dp(2))
                words.bind(minimum_height=words.setter("height"))
                name, description = descriptions[kind]
                words.add_widget(WrappedLabel(text=name))
                words.add_widget(WrappedLabel(text=description,color=MUTED,font_size=sp(11)))
                row.add_widget(words)
                switch = RuleSwitch(active=getattr(settings,key))
                switch.bind(active=lambda _, active, field=key: self.on_notification_rule(field,active))
                row.add_widget(switch)
                self.notification_switches[key] = switch
                self.settings_panel.add_widget(row)
        self.notification_status = WrappedLabel(text="Preview sends nothing. Send enabled alerts posts selected phone notifications.",color=MUTED,font_size=sp(11))
        self.settings_panel.add_widget(self.notification_status)
        self.alert_session_label = WrappedLabel(text="Test an end-of-day session (1–1260)",color=MUTED,font_size=sp(11))
        self.settings_panel.add_widget(self.alert_session_label)
        test_row = BoxLayout(size_hint_y=None,height=dp(44),spacing=dp(8))
        self.alert_session = EditingField(text="1260",multiline=False,input_filter="int",input_type="number",font_size=sp(13),
                                      size_hint_x=None,width=dp(70),padding=(dp(8),dp(12)),
                                      background_normal="",background_active="",background_color=(.12,.17,.23,1),
                                      foreground_color=TEXT,cursor_color=PRICE_COLOR)
        self.preview_alert_button = LabButton(text="Preview EOD alerts")
        self.preview_alert_button.bind(on_release=self.preview_eod_alerts)
        test_row.add_widget(self.alert_session)
        test_row.add_widget(self.preview_alert_button)
        self.settings_panel.add_widget(test_row)
        self.phone_test_button = LabButton(text="Test iPhone notification" if platform=="ios" else "Test Android phone notification")
        self.phone_test_button.bind(on_release=self.test_phone_notification)
        self.settings_panel.add_widget(self.phone_test_button)
        if platform=="android" and self.yahoo_enabled:
            self.background_test_button=LabButton(text="Test background notification")
            self.background_test_button.bind(on_release=self.test_background_notification)
            self.settings_panel.add_widget(self.background_test_button)
        self.eod_deliver_button = LabButton(text="Send enabled alerts")
        self.eod_deliver_button.font_size = sp(11)
        self.eod_deliver_button.bind(on_release=self.deliver_eod_alerts)
        self.settings_panel.add_widget(self.eod_deliver_button)
        self.alert_preview = WrappedLabel(text="No alert preview yet.",color=MUTED,font_size=sp(12))
        self.settings_panel.add_widget(self.alert_preview)
        self.last_alerts = ()
        if self.yahoo_enabled:
            self.preview_alert_button.disabled = True
            self.phone_test_button.disabled = platform not in ("android","ios")
            self.eod_deliver_button.disabled = True
            self.notification_status.text = "Daily checks use the enabled saved SMAs and signal types."
            for widget in (self.alert_session_label,test_row,self.preview_alert_button,self.eod_deliver_button,self.alert_preview):
                if widget.parent is not None:
                    widget.parent.remove_widget(widget)

    def _build_api_settings(self):
        panel = Panel()
        self.settings_content.add_widget(panel)
        panel.add_widget(WrappedLabel(text=f"DATA CONNECTION · {APP_VERSION}", bold=True))
        panel.add_widget(WrappedLabel(
            text="Requests run on launch, your actions, or enabled daily notification checks. "
                 "Downloaded history survives closing the app.",
            color=MUTED, font_size=sp(12)))
        self.api_status = WrappedLabel(text="No data request completed yet.", color=MUTED, font_size=sp(12))
        panel.add_widget(self.api_status)
        for title, name, callback in (
            ("Check data connection", "api_check_button", lambda _: self.check_yahoo_source(force=True)),
            ("Refresh selected prices", "api_refresh_button", lambda _: self.refresh_current_prices()),
            ("Refresh all selected history", "api_full_button", lambda _: self.refresh_current_prices(full=True)),
            ("View data request log", "api_log_button", self.show_api_log),
            ("Clear downloaded prices and search results", "api_clear_button", self.confirm_clear_market_data),
        ):
            button = LabButton(text=title)
            setattr(self, name, button)
            button.bind(on_release=callback)
            panel.add_widget(button)

    def _update_api_status(self):
        if not hasattr(self, "api_status"):
            return
        from .schedule import SGT
        operations = self.model.data_provider.cache.operations(1)
        if operations:
            at, operation, symbol, status, detail = operations[0]
            self.api_status.text = display_text(f"Last event: {operation} · {symbol} · {status}\n"
                                    f"{datetime.fromtimestamp(at, SGT):%Y-%m-%d %H:%M:%S} SGT"
                                    + (f"\n{detail}" if detail else ""))
            self.api_status.color = ERROR if status in ("failed","stale","deferred") else MUTED
        blocked = self._source_check_busy or self.history_loading or self.search_busy or self.busy
        for name in ("api_check_button", "api_refresh_button", "api_full_button", "api_clear_button"):
            getattr(self, name).disabled = blocked

    def check_yahoo_source(self, *_, force=False):
        if self.closed or not self.yahoo_enabled or self._source_check_busy:
            return
        self._source_check_busy = True
        self._update_api_status()
        future = self.market_executor.submit(self.model.data_provider.health_check, force=force)
        future.add_done_callback(lambda done: self._on_ui(lambda: self._source_check_complete(done, force)))

    def _source_check_complete(self, future, explicit):
        self._source_check_busy = False
        try:
            success, warning = future.result()
        except Exception:
            success, warning = False, "Unable to check the data connection from this device. Saved data remains available."
        self.source_warning.text = "" if success else display_text(warning)
        self._refresh_saved()
        # Startup success stays quiet. Explicit tests have a result in Settings.
        if explicit and success:
            self.api_status.text = "Data connection check succeeded."
        self._update_api_status()

    def retry_quote(self, security, button):
        """Refresh one saved security without navigating or retuning any SMA."""
        if self.busy or self.history_loading or self.closed:
            return
        if security.key == self.model.dataset.counter and self.model.dataset.prices:
            self.refresh_current_prices()
            return
        button.disabled = True
        button.text = 'Checking…'

        def complete(future):
            if self.closed:
                return
            try:
                future.result()
            except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                self.message(display_text(exc), True)
            button.disabled = False
            button.text = f'Retry {security.ticker} prices'
            self._refresh_saved()

        future = self.market_executor.submit(self.model.data_provider.historical_data, security, force=True)
        future.add_done_callback(lambda done: self._on_ui(lambda: complete(done)))

    def refresh_current_prices(self, *_, full=False):
        if self.closed or self.history_loading or self.busy:
            return
        data, result = self.model.dataset, self.model.result
        if getattr(data, "is_simulated", True) or not data.prices:
            self.api_status.text = "Select a company first to load its daily price history."
            return
        self._history_token += 1
        token = self._history_token
        self.history_loading = True
        self._set_busy(False)
        was_saved = self.model.viewing_saved
        security = self.model.security(data.counter)
        def work():
            updated = self.model.data_provider.historical_data(security, force=True, full=full)
            updated_result = (self.model.result_for_dataset(updated, result.period, result.target_frequency,result.history_start,result.history_end)
                              if result else None)
            return updated, updated_result
        future = self.market_executor.submit(work)
        future.add_done_callback(lambda done: self._on_ui(
            lambda: self._refresh_history_complete(done, token, was_saved)))
        self._update_api_status()

    def _refresh_history_complete(self, future, token, was_saved):
        if token != self._history_token:
            return
        self.history_loading = False
        self._set_busy(False)
        try:
            data, result = future.result()
            # A price retry cannot discard a pending history edit or unfreeze a saved window.
            start, end, editing = self.model.history_start, self.model.history_end, self.model.editing_line_id
            self.model.apply_dataset(data)
            self.model.history_start, self.model.history_end, self.model.editing_line_id = start, end, editing
            if result:
                self.model.apply_result(result)
                self.model.viewing_saved = was_saved
                self.model.period_preserved = True
            self.refresh()
            warning = getattr(self.model.data_provider, "last_warning", "")
            if not data.stale:
                self.source_warning.text = ""
            self.api_status.text = display_text(warning) if warning else f"History refreshed through {data.dates[-1]}. Selected SMA period is unchanged."
            self.message(self.api_status.text, bool(warning), quiet=not warning)
        except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
            self.api_status.text = display_text(error)
        self._update_api_status()

    def show_api_log(self, *_):
        from .diagnostics import diagnostic_report
        content = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(12))
        self.api_log_status = WrappedLabel(text="Copy this report to share an error. HTTP rows show network requests; CACHE rows send none.",
                                           color=MUTED,font_size=sp(11))
        content.add_widget(self.api_log_status)
        self.api_log_limit = 100
        self.api_log_scroll = ScrollView(do_scroll_x=False,bar_width=dp(4),scroll_type=["content","bars"])
        self.api_log_entries = BoxLayout(orientation="vertical",size_hint_y=None,spacing=dp(8))
        self.api_log_entries.bind(minimum_height=self.api_log_entries.setter("height"))
        self.api_log_scroll.add_widget(self.api_log_entries)
        content.add_widget(self.api_log_scroll)
        def refresh(*_):
            self._reset_scroll(self.api_log_scroll)
            self.api_log_report = diagnostic_report(
                self.model.data_provider.cache,platform,
                getattr(self.model.data_provider,"transport_name","Test transport"),
                self.model.dataset,limit=self.api_log_limit,public_view=True)
            self.api_log_entries.clear_widgets()
            # Separate small textures avoid the GPU size limit of one giant label.
            for block in self.api_log_report.split("\n\n"):
                card = Panel()
                card.add_widget(WrappedLabel(text=block,font_size=sp(11)))
                self.api_log_entries.add_widget(card)
            self.api_log_scroll.scroll_y = 1
        def older(*_):
            previous_limit = self.api_log_limit
            self.api_log_limit += 100
            refresh()
            cards = list(reversed(self.api_log_entries.children))
            if len(cards)>previous_limit+1:
                first_older = cards[previous_limit+1]
                def reveal(*_):
                    if first_older.parent is self.api_log_entries:
                        self.api_log_scroll.scroll_to(first_older,padding=dp(4),animate=False)
                Clock.schedule_once(reveal,.1)
        def copy(*_):
            try:
                from kivy.core.clipboard import Clipboard
                Clipboard.copy(self.api_log_report)
                self.api_log_status.text = "Report copied. Paste it into this chat with the action that failed."
            except Exception:
                self.api_log_status.text = "Clipboard unavailable. Share a screenshot of the relevant calls."
        for title, callback in (("Copy diagnostic report",copy),("Refresh log (no API call)",refresh),
                                ("Load older calls",older)):
            button = LabButton(text=title)
            button.bind(on_release=callback)
            content.add_widget(button)
        close = LabButton(text="Close")
        content.add_widget(close)
        popup = Popup(title="Request log · newest first", content=content, size_hint=(.94,.88))
        self.api_log_popup = popup
        close.bind(on_release=popup.dismiss)
        refresh()
        popup.open()

    def confirm_clear_market_data(self, *_):
        if self.history_loading or self.search_busy or self._source_check_busy:
            return
        content = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(12))
        content.add_widget(WrappedLabel(
            text="Clear downloaded prices and cached search results? Saved SMA parameters, company identities "
                 "and preferences will remain. Opening a saved line afterwards needs a download."))
        cancel, clear = LabButton(text="Cancel"), LabButton(text="Clear downloaded data")
        content.add_widget(cancel)
        content.add_widget(clear)
        popup = Popup(title="Clear downloaded data?", content=content, size_hint=(.94,None), height=dp(300))
        self.clear_data_popup = popup
        cancel.bind(on_release=popup.dismiss)
        def confirmed(*_):
            self.model.data_provider.cache.clear_downloads()
            self.model.apply_dataset(self.model.data_provider.initial_dataset())
            self._syncing_controls = True
            try:
                self.counter.text = self.model.dataset.counter
                self.scenario.values = (self.model.dataset.scenario,)
                self.scenario.text = self.model.dataset.scenario
            finally:
                self._syncing_controls = False
            popup.dismiss()
            self.refresh()
            self.show_library()
            self.api_status.text = "Downloaded data cleared; saved SMA parameters are retained."
        clear.bind(on_release=confirmed)
        popup.open()

    def on_notification_rule(self, key, active):
        if getattr(self,"_reverting_rule",False):
            return
        try:
            settings = replace(self.model.store.notification_settings(), **{key:active})
            self.model.store.save_notification_settings(settings)
            self.sync_notification_schedule()
            self.last_alerts = ()
            self.alert_preview.text = "Notification types changed. Press Preview EOD alerts to refresh."
        except (ValueError,sqlite3.Error) as error:
            self._reverting_rule = True
            self.notification_switches[key].active = not active
            self._reverting_rule = False
            self.notification_status.text = str(error)

    def preview_eod_alerts(self, *_):
        self.alert_session.focus = False
        try:
            self.notification_status.text = "Preview only · no notification was sent."
            try:
                session = int(self.alert_session.text)
            except ValueError:
                raise ValueError("Enter a valid EOD session number, such as 1260.") from None
            # Preserve legacy preferences in SQLite, but never expose or dispatch
            # their email channel in this phone-only application.
            settings = replace(self.model.store.notification_settings(), email_buy=False, email_monitor=False)
            self.last_alerts = tuple(alert for line in self.model.saved_lines()
                                    for alert in evaluate_dataset_eod(self.model.dataset,line,settings,session)
                                    if alert.channel == "phone")
            self.alert_preview.text = ("\n\n".join(
                f"{alert.channel.upper()} PREVIEW · {alert.subject}\n{alert.body}" for alert in self.last_alerts)
                or "No alerts at this close. Check saved-line channels, notification types, session and SMA warm-up.")
            if not self.model.saved_lines():
                self.alert_preview.text = "Save an SMA line with the heart before testing notifications."
            return self.last_alerts
        except (ValueError,sqlite3.Error) as error:
            self.last_alerts = ()
            self.alert_preview.text = str(error) if str(error) else "Enter a valid EOD session number."
            return ()

    def _on_ui(self, callback):
        Clock.schedule_once(lambda _: callback() if not self.closed else None, 0)

    def test_phone_notification(self, *_):
        self._record_notification_test("requested", "Test phone notification requested; no market signal or API request.")
        def permitted(allowed):
            self._on_ui(lambda: self._post_test_phone(allowed))
        try:
            phone_notifier_class().request_permission(permitted)
        except RuntimeError as error:
            self.notification_status.text = str(error)
            self._record_notification_test("failed", "Test could not start. Check phone notification setup.")

    def _record_notification_test(self, status, detail):
        if self.yahoo_enabled:
            self.model.data_provider.cache.operation("notification-test", phone_system_name(), status, detail)

    def test_background_notification(self, *_):
        self.finish_editing()
        def post(allowed):
            if not allowed:
                self.notification_status.text="Allow Android notifications before running the background test."
                self.model.data_provider.cache.operation("notification-test-background","Android","blocked",self.notification_status.text)
                return
            try:
                self.sync_notification_schedule()
                from jnius import autoclass
                context=autoclass("org.kivy.android.PythonActivity").mActivity
                self.notification_status.text=autoclass("org.thewongphoto.smaanalyzer.SmaAlertBridge").testBackground(context)
                self.model.data_provider.cache.operation("notification-test-background","Android","requested",self.notification_status.text)
            except Exception as error:
                self.notification_status.text="Background test could not be queued. Share the data request log."
                self.model.data_provider.cache.operation("notification-test-background","Android","failed",
                    f"Background test queue failed; {type(error).__name__}.")
        try:
            phone_notifier_class().request_permission(lambda allowed:self._on_ui(lambda:post(allowed)))
        except RuntimeError:
            post(False)

    def _post_test_phone(self, allowed):
        if not allowed:
            self.notification_status.text = "Notification permission denied. Enable it in phone Settings to test again."
            self._record_notification_test("permission_denied", "Test phone notification not posted; notification permission denied.")
            return
        try:
            alert = Alert("phone","test",self.model.dataset.counter,self.model.dataset.scenario,2,12,0,
                          "Crosspoints · Test", "Notification test · Phone notifications are working."
                          if self.yahoo_enabled else "SIMULATED TEST · Phone notifications are working.")
            receipt=phone_notifier_class()().send(alert)
            self._record_notification_test("ok", "Test phone notification posted; OS accepted it. No market signal or API request. " +
                                           (receipt if isinstance(receipt,str) else ""))
            self.sync_notification_schedule()
            self.notification_status.text = f"{phone_system_name()} test notification posted. Check " + ("Notification Center." if platform=="ios" else "the notification shade.")
            if isinstance(receipt,str):
                self.notification_status.text+="\n"+receipt
        except RuntimeError as error:
            self.notification_status.text = str(error)
            self._record_notification_test("failed", "Test phone notification not confirmed. Check phone notification permission and device setup.")

    def _delivery_controls(self, busy):
        self.delivery_busy = busy
        self.eod_deliver_button.disabled = busy
        self.phone_test_button.disabled = busy

    def deliver_eod_alerts(self, *_):
        alerts = self.preview_eod_alerts()
        if not alerts:
            return
        self._delivery_controls(True)
        def after_permission(allowed):
            def continue_delivery():
                if allowed:
                    self._run_delivery(alerts)
                else:
                    self._delivery_controls(False)
                    self.notification_status.text = "Notification permission denied. Enable it in Android Settings to send alerts."
            self._on_ui(continue_delivery)
        try:
            phone_notifier_class().request_permission(after_permission)
        except RuntimeError:
            self._run_delivery(alerts)

    def _run_delivery(self, alerts):
        # Keep this boundary phone-only even if called with legacy alert objects.
        phone_alerts = tuple(alert for alert in alerts if alert.channel == "phone")
        cache = self.model.data_provider.cache if self.yahoo_enabled else None
        future = self.executor.submit(lambda: deliver_alerts(self.model.store, phone_alerts, cache=cache))
        future.add_done_callback(lambda completed: self._on_ui(lambda: self._finish_alert_delivery(completed)))

    def _finish_alert_delivery(self, future):
        self._delivery_controls(False)
        try:
            self.notification_status.text = "\n".join(future.result())
        except RuntimeError as error:
            self.notification_status.text = str(error)
        except Exception:
            self.notification_status.text = "Delivery could not be confirmed. Check Android notification permission and try again."

    def _crossing_table(self, rows):
        table = GridLayout(cols=3, size_hint_y=None, row_default_height=dp(30),
                           row_force_default=True,spacing=dp(3))
        table.bind(minimum_height=table.setter("height"))
        for title in (("Date" if self.yahoo_enabled else "Session"),"Crossing price","SMA at cross"):
            table.add_widget(Label(text=title,color=MUTED,font_size=sp(12)))
        for row in rows:
            for value in row:
                table.add_widget(Label(text=value,color=TEXT,font_size=sp(12)))
        return table

    def _add_investment_horizon(self, container, callback, default="1Y", heading_text=None, heading_muted=False):
        """Shared horizon chips/Custom input for the guide and the selected SMA (design 2b)."""
        prefix = "$"
        heading = WrappedLabel(text=heading_text or f"If you invested {prefix}100 per buy for the past:",
                               bold=not heading_muted, color=MUTED if heading_muted else TEXT,
                               font_size=sp(13 if heading_muted else 14))
        container.add_widget(heading)
        period = ChipSelector(("1Y", "3Y", "5Y", "Max", "Custom"), text=default)
        container.add_widget(period)
        custom_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        custom_row.add_widget(WrappedLabel(text="Years of history", font_size=sp(14), pos_hint={"center_y": .5}))
        years = CustomValueField(text="2", hint_text="Years", size_hint_x=None, width=dp(84))
        custom_row.add_widget(years)
        custom_row.add_widget(LabButton(text="Apply", on_release=callback, size_hint_x=None, width=dp(82)))
        holder = PreferenceReveal(custom_row, detach_when_hidden=True)
        container.add_widget(holder)
        period.bind(on_select=callback)
        years.bind(on_text_validate=callback, focus=self._editor_focus)
        return heading, period, years, holder

    BACKTEST_ROWS = (("crossings", "Crossings"), ("dca", "Equal intervals"), ("random", "Random"))

    def _build_comparison(self, panel):
        """Use the same three column widths for the headings and every strategy."""
        widths = (.37, .33, .30)
        heading = BoxLayout(size_hint_y=None, height=sp(38), spacing=dp(6))
        for index, title in enumerate(("Strategy", "Ending value\nReturn", "vs crossings")):
            heading.add_widget(WrappedLabel(text=title, font_size=sp(12), color=MUTED,
                                            size_hint_x=widths[index], halign="right" if index else "left",
                                            pos_hint={"center_y": .5}))
        panel.add_widget(heading)
        self.backtest_values, self.backtest_returns = {}, {}
        self.backtest_gaps, self.backtest_differences = {}, {}
        self.backtest_captions, self.backtest_subcaptions, self.backtest_info_buttons = {}, {}, {}

        def column(parent, width):
            box = BoxLayout(orientation="vertical", spacing=dp(1), size_hint=(width, None),
                            pos_hint={"center_y": .5})
            box.bind(minimum_height=box.setter("height"))
            parent.add_widget(box)
            return box

        for key, title in self.BACKTEST_ROWS:
            divider = Widget(size_hint_y=None, height=dp(1))
            with divider.canvas:
                Color(*BORDER)
                rect = Rectangle(pos=divider.pos, size=divider.size)
            divider.bind(pos=lambda w, pos, line=rect: setattr(line, "pos", pos),
                         size=lambda w, size, line=rect: setattr(line, "size", size))
            panel.add_widget(divider)
            row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
            if key == "crossings":
                words = column(row, widths[0])
            else:
                help_button = StrategyHelp(size_hint_x=widths[0])
                help_button.bind(on_release=lambda _, scenario=key: self.show_backtest_help(scenario))
                self.backtest_info_buttons[key] = help_button
                row.add_widget(help_button)
                words = column(help_button, 1)
                help_button.add_widget(IconSymbol("info", size=(dp(20), dp(24)), pos_hint={"center_y": .5}))
            caption = WrappedLabel(text=title, font_size=sp(13), bold=True)
            words.add_widget(caption)
            self.backtest_captions[key] = caption
            if key != "dca":
                sub = WrappedLabel(text="500 samples" if key == "random" else "", color=MUTED, font_size=sp(12))
                words.add_widget(sub)
                self.backtest_subcaptions[key] = sub

            values = column(row, widths[1])
            self.backtest_values[key] = BacktestNumber(15, bold=True, color=TEXT)
            self.backtest_returns[key] = BacktestNumber(13, bold=True, color=MUTED)
            values.add_widget(self.backtest_values[key])
            values.add_widget(self.backtest_returns[key])
            gaps = column(row, widths[2])
            if key == "crossings":
                self.backtest_baseline = WrappedLabel(text="Baseline", color=MUTED, font_size=sp(12), halign="right")
                gaps.add_widget(self.backtest_baseline)
            else:
                self.backtest_gaps[key] = BacktestNumber(14, bold=True, color=TEXT)
                self.backtest_differences[key] = BacktestNumber(12, color=MUTED)
                gaps.add_widget(self.backtest_gaps[key])
                gaps.add_widget(self.backtest_differences[key])

            def fit(*_, target=row, cells=(words, values, gaps)):
                target.height = max(dp(48), *(cell.height for cell in cells))
            for cell in (words, values, gaps):
                cell.bind(height=fit)
            panel.add_widget(row)

    def _refresh_table(self):
        # Keep the controls alive: refreshing after a save/hide must retain the period.
        if not hasattr(self, "backtest_period"):
            panel = self.table_panel
            title_row = BoxLayout(size_hint_y=None, height=dp(30))
            self.backtest_section_title = WrappedLabel(text="Backtest", bold=True, font_size=sp(17),
                                                       pos_hint={"center_y": .5})
            title_row.add_widget(self.backtest_section_title)
            self.backtest_unit = WrappedLabel(text="", color=MUTED, font_size=sp(12), halign="right",
                                              size_hint_x=None, width=dp(120), pos_hint={"center_y": .5})
            title_row.add_widget(self.backtest_unit)
            panel.add_widget(title_row)
            (self.backtest_heading, self.backtest_period,
             self.backtest_years, self.backtest_custom_holder) = self._add_investment_horizon(
                panel, self._refresh_backtest,
                heading_text="Amount invested per strategy",
                heading_muted=True)
            self.backtest_contribution = WrappedLabel(color=MUTED, font_size=sp(12), bold=True)
            panel.add_widget(self.backtest_contribution)
            self.backtest_details = WrappedLabel(color=MUTED, font_size=sp(12))
            panel.add_widget(self.backtest_details)
            self._build_comparison(panel)
            panel.add_widget(WrappedLabel(text="Returns use the amount invested. The last column compares "
                                              "ending values with crossings.", color=MUTED, font_size=sp(12)))
            self.backtest_stat = BoxLayout(size_hint_y=None, height=dp(64), spacing=dp(12), padding=dp(12))
            with self.backtest_stat.canvas.before:
                Color(*SUNKEN)
                stat_rect = RoundedRectangle(radius=[dp(12)])
            self.backtest_stat.bind(pos=lambda widget, _: setattr(stat_rect, "pos", widget.pos),
                                    size=lambda widget, _: setattr(stat_rect, "size", widget.size))
            self.backtest_rank = Label(text="—", bold=True, font_size=sp(22), color=ACCENT,
                                       size_hint_x=None, pos_hint={"center_y": .5})
            self.backtest_rank.bind(texture_size=lambda widget, size: setattr(widget, "width", size[0] + dp(4)))
            self.backtest_stat.add_widget(self.backtest_rank)
            self.backtest_note = WrappedLabel(text="", color=MUTED, font_size=sp(12))
            self.backtest_stat.add_widget(self.backtest_note)
            self.backtest_note.bind(height=lambda _, height: setattr(self.backtest_stat, "height",
                                                                     max(dp(64), height + dp(24))))
            panel.add_widget(self.backtest_stat)
            panel.add_widget(WrappedLabel(text="Excludes fees, taxes and currency moves. An estimate from past "
                                               "prices, not a forecast.", color=MUTED, font_size=sp(11)))
            self.crossing_details_button = LabButton(text="All upward crossings  ›")
            self.crossing_details_button.bind(on_release=self.show_more_crossings)
            panel.add_widget(self.crossing_details_button)
        self.backtest_subcaptions["crossings"].text = self.model.current_line_name() if self.model.result else ""
        self._refresh_backtest()

    def show_color_picker(self,*_):
        saved=self.model.current_saved_line()
        if saved is None:
            return
        content=BoxLayout(orientation="vertical",spacing=dp(8),padding=dp(12),size_hint_y=None)
        content.bind(minimum_height=content.setter("height"))
        content.add_widget(WrappedLabel(text=f"{saved.display_name} · choose a colour for this SMA.",color=MUTED))
        grid=GridLayout(cols=4,spacing=dp(8),size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        current=saved_color(self.model.store.line_color_index(saved))
        self.color_buttons={}
        self.color_status=WrappedLabel(text="",color=ERROR,font_size=sp(11))
        for index,(name,rgba) in enumerate(zip(COLOR_NAMES,COLOR_CHOICES)):
            button=ColorOption(text=name,swatch=rgba,selected=tuple(rgba)==tuple(current))
            button.bind(on_release=lambda _,choice=index:self._apply_line_color(saved.id,choice))
            self.color_buttons[index]=button
            grid.add_widget(button)
        content.add_widget(grid)
        content.add_widget(self.color_status)
        self.color_popup=BottomSheet(self,content,title="Choose SMA colour",height_ratio=.6)
        self.color_popup.open()

    def _apply_line_color(self,line_id,choice):
        try:
            self.model.store.set_color(line_id,choice)
            self.refresh()
            self.color_popup.dismiss()
        except (ValueError,sqlite3.Error) as error:
            self.color_status.text=str(error)

    def show_rename_line(self,*_,line=None):
        saved=line or self.model.current_saved_line()
        if saved is None:
            return
        self.finish_editing()
        content=BoxLayout(orientation="vertical",spacing=dp(10),padding=(dp(16),dp(8),dp(16),dp(16)))
        # Design 09 sheet: handle, title and line identity, Done at the top right.
        handle=AnchorLayout(size_hint_y=None,height=dp(12))
        grip=Widget(size_hint=(None,None),size=(dp(40),dp(4)))
        with grip.canvas:
            Color(*BORDER)
            grip_rect=RoundedRectangle(radius=[dp(2)])
        grip.bind(pos=lambda widget,_:setattr(grip_rect,"pos",widget.pos),size=lambda widget,_:setattr(grip_rect,"size",widget.size))
        handle.add_widget(grip)
        content.add_widget(handle)
        header=BoxLayout(size_hint_y=None,height=dp(52),spacing=dp(8))
        titles=BoxLayout(orientation="vertical")
        titles.add_widget(WrappedLabel(text="Edit line",bold=True,font_size=sp(20)))
        titles.add_widget(WrappedLabel(text=f"{self.model.security(saved.counter).ticker} · {sma_label(saved.period)} · "
                                            f"target {saved.target_frequency}/year",color=MUTED,font_size=sp(13)))
        header.add_widget(titles)
        self.rename_save_button=LabButton(text="Done",size_hint_x=None,width=dp(72),pos_hint={"center_y":.5})
        self.rename_save_button.fill=SURFACE_PANEL
        self.rename_save_button.color=ACCENT
        self.rename_save_button.font_size=sp(16)
        self.rename_save_button._draw()
        header.add_widget(self.rename_save_button)
        content.add_widget(header)
        scroll=ScrollView(do_scroll_x=False)
        fields=BoxLayout(orientation="vertical",size_hint_y=None,spacing=dp(8))
        fields.bind(minimum_height=fields.setter("height"))
        fields.add_widget(WrappedLabel(text="Name",bold=True,font_size=sp(15)))
        self.rename_editor=EditingField(text=saved.custom_name,hint_text="Name your saved SMA",multiline=False,
            size_hint_y=None,height=dp(52),font_size=sp(16),padding=dp(12),foreground_color=TEXT,
            background_normal="",background_active="",background_color=BG)
        fields.add_widget(self.rename_editor)
        fields.add_widget(WrappedLabel(text=f"Leave blank to use {sma_label(saved.period)}.",color=MUTED,font_size=sp(13)))
        self.rename_status=WrappedLabel(text="",color=ERROR,font_size=sp(12))
        fields.add_widget(self.rename_status)
        fields.add_widget(WrappedLabel(text="Colour",bold=True,font_size=sp(15)))
        grid=GridLayout(cols=4,spacing=dp(8),size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        self.edit_line_color = None
        current=saved_color(self.model.store.line_color_index(saved))
        self.edit_line_colors={}
        def choose_color(index):
            self.edit_line_color=index
            for key,button in self.edit_line_colors.items():
                button.selected=key==index
        for index,(name,rgba) in enumerate(zip(COLOR_NAMES,COLOR_CHOICES)):
            button=ColorOption(text=name,swatch=rgba,selected=tuple(rgba)==tuple(current))
            button.bind(on_release=lambda _,index=index:choose_color(index))
            self.edit_line_colors[index]=button
            grid.add_widget(button)
        fields.add_widget(grid)
        self.rename_archive_button=LabButton(text="Archive line")
        self.rename_archive_button.color=ERROR
        self.rename_archive_button.fill=BG
        self.rename_archive_button._draw()
        self.rename_cancel_button=LabButton(text="Cancel")
        fields.add_widget(self.rename_archive_button)
        fields.add_widget(self.rename_cancel_button)
        scroll.add_widget(fields)
        content.add_widget(scroll)
        self.rename_popup=ScreenPopup(self,title="",title_size=0,separator_height=0,content=content,
                                      size_hint=(None,None),background="",background_color=SURFACE_PANEL)
        self.bind(size=self._position_rename_popup,pos=self._position_rename_popup)
        def dismiss(*_):
            self.rename_editor.focus=False
            self.unbind(size=self._position_rename_popup,pos=self._position_rename_popup)
        self.rename_popup.bind(on_dismiss=dismiss)
        def save_name(*_):
            try:
                self.model.store.rename(saved.id,self.rename_editor.text)
                if self.edit_line_color is not None:
                    self.model.store.set_color(saved.id,self.edit_line_color)
                self.rename_popup.dismiss()
                self.refresh()
            except (ValueError,sqlite3.Error) as error:
                self.rename_status.text=str(error)
        self.rename_save_button.bind(on_release=save_name)
        def archive(*_):
            if self.on_delete(saved):
                self.rename_popup.dismiss()
                self.saved_sheet.dismiss()
                self.message("Line archived. Restore it from Archive on Home.",quiet=True)
            else:
                self.rename_status.text="Could not archive this line. Please try again."
        self.rename_archive_button.bind(on_release=archive)
        self.rename_cancel_button.bind(on_release=lambda *_:self.rename_popup.dismiss())
        self.rename_editor.bind(on_text_validate=save_name,focus=self._editor_focus)
        self._position_rename_popup()
        self.rename_popup.open()
        Clock.schedule_once(lambda _:setattr(self.rename_editor,"focus",True) if self.rename_popup._is_open else None,.1)

    def _position_rename_popup(self,*_):
        popup=getattr(self,"rename_popup",None)
        if popup is not None:
            popup.size=(min(dp(500),self.width*.94),min(dp(580),max(dp(180),self.height-dp(24))))
            popup.pos=(self.center_x-popup.width/2,self.center_y-popup.height/2)

    def _refresh_backtest(self, *_):
        custom = self.backtest_period.text == "Custom"
        if not custom:
            self.backtest_years.focus = False
        self.backtest_custom_holder.show(custom,animate=True)
        self.backtest_report = None
        self.backtest_unit.text = "$100 per buy"
        self.backtest_heading.text = "Amount invested per strategy"
        self.backtest_contribution.text = ""
        self.backtest_rank.text = "—"
        self.backtest_note.text = ""
        self.crossing_details_button.disabled = self.model.result is None
        for group in (self.backtest_values, self.backtest_returns, self.backtest_gaps, self.backtest_differences):
            for label in group.values():
                label.text = "—"
        for label in self.backtest_returns.values():
            label.color = MUTED
        if self.model.result is None:
            self.backtest_details.text = "Optimize or view a saved SMA to compare investments."
            return
        try:
            data, result = self.model.dataset, self.model.result
            dates = data.dates if not getattr(data, "is_simulated", True) else None
            sessions = period_sessions(self.backtest_period.text, self.backtest_years.text, len(data.prices), dates)
            report = compare_investments(data.prices, result.sma, result.events, sessions, dates)
            self.backtest_report = report
            count = len(report.crossings.indices)
            self.backtest_heading.text = f"${report.crossings.invested:,.0f} invested per strategy"
            self.backtest_contribution.text = f"{count} {'buy' if count == 1 else 'buys'} each · " + backtest_span(data, report, dates)
            self.backtest_details.text = ""
            if report.outperformance_percent is not None:
                self.backtest_rank.text = f"{report.outperformance_percent:.0f}%"
                self.backtest_note.text = ("of the 500 random samples paid a higher average price than the "
                                           "crossing buys.")
            else:
                self.backtest_note.text = "No upward crossings in this period. There were no purchases to compare."
            for key, value in self.backtest_values.items():
                scenario = getattr(report, key)
                value.text = dollars(scenario.ending_value)
                rate = self.backtest_returns[key]
                rate.text = signed_percent(scenario.return_percent)
                rate.color = ACCENT if rate.text.startswith("+") else ERROR if rate.text.startswith("−") else MUTED
                if key != "crossings" and report.crossings.invested:
                    gap = scenario.ending_value - report.crossings.ending_value
                    self.backtest_gaps[key].text = dollars(gap, signed=True)
                    self.backtest_differences[key].text = signed_percent(scenario.difference_percent(report.crossings))
        except ValueError as error:
            self.backtest_details.text = str(error)
        self.refresh_guide()

    def show_backtest_help(self, scenario):
        if scenario == "dca":
            text = ("This scenario follows the popular dollar cost averaging strategy. "
                    + ("It invests USD 100 at the dividend/split-adjusted daily close " if self.yahoo_enabled
                       else "It invests $100 at the EOD price ") + "at the start of each of N equal periods, "
                    "including the start of the chosen period when N is 1.")
        else:
            text = ("This scenario assumes the most common average price of 500 different scenarios "
                    "of investing N times in the chosen period. Each scenario uses a different random seed "
                    "and N distinct EOD purchase dates. Average purchase prices are rounded to the nearest dollar; "
                    "the most frequent dollar value defines the most common group. The displayed ending value "
                    "uses an actual sample closest to that dollar value, with $100 invested at each purchase. "
                    "The outperformance percentage counts random samples whose arithmetic average purchase price "
                    "is strictly higher than the average crossing price. Ties are excluded.")
            report = self.backtest_report
            if report is not None and report.random_mode is not None:
                mode = report.random_mode
                text += f" The most common price was ${mode.rounded_price:,.0f} ({mode.frequency} of 500 samples)."
        content = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(12))
        scroll = ScrollView()
        label = WrappedLabel(text=text, font_size=sp(14))
        scroll.add_widget(label)
        content.add_widget(scroll)
        close = LabButton(text="Close")
        content.add_widget(close)
        self.backtest_help_popup = BottomSheet(self,content,
            title="Dollar cost averaging" if scenario == "dca" else "Most common random scenario",height_ratio=.6)
        close.bind(on_release=self.backtest_help_popup.dismiss)
        self.backtest_help_popup.open()

    def show_more_crossings(self, *_):
        if self.model.result is None:
            return
        self.full_table_panel.clear_widgets()
        data, result = self.model.dataset, self.model.result
        self.full_table_panel.add_widget(WrappedLabel(
            text=f"{self.model.security(data.counter).name} · {self.model.current_line_name()} · {sma_label(result.period)} · target {result.target_frequency}/yr · {len(result.events)} upward crossings", bold=True))
        self.full_crossover_table = self._crossing_table(self.model.event_rows())
        self.full_table_panel.add_widget(self.full_crossover_table)
        self._navigate("crossovers")
        self.full_crossovers_scroll.scroll_y = 1

    def close(self):
        self.closed = True
        if hasattr(self,'_guide_temp'):self._guide_temp.cleanup()
        welcome=getattr(self,"welcome_popup",None)
        if welcome is not None and welcome._is_open:
            welcome.dismiss(animation=False)
        self._cancel_optimization.set()
        self.optimization_overlay.dismiss()
        self.manager.transition.stop()
        self._close_selectors(animate=False)
        for child in list(self.children):
            if isinstance(child,BottomSheet):
                child.dismiss(animate=False)
        self._editor_scroll_trigger.cancel()
        self.finish_editing()
        self._search_token += 1
        self._history_token += 1
        self._guide_job += 1
        self.preference_reveal.show(False)
        self.chart._cancel_selection()
        self.guide_chart._cancel_selection()
        self.market_executor.shutdown(wait=False, cancel_futures=True)
        self.contact_executor.shutdown(wait=False, cancel_futures=True)
        self.executor.shutdown(wait=False, cancel_futures=True)


class SMAStockAnalyzerApp(App):
    icon = str(APP_LOGO)
    title = "Crosspoints"

    def build(self):
        Window.clearcolor = BG
        if platform not in ("android", "ios"):
            Window.minimum_width = dp(320)
            Window.minimum_height = dp(480)
        try:
            # Avoid evaluating user_data_dir when an explicit writable path is supplied.
            configured = os.environ.get("SMA_ANALYZER_DATA_DIR")
            if configured:
                directory = Path(configured)
            elif platform not in ("android", "ios"):
                from .paths import data_directory
                directory = data_directory()
            else:
                directory = Path(self.user_data_dir)
            from .providers import create_provider
            source = os.environ.get("SMA_DATA_SOURCE","yahoo")
            provider = create_provider(directory,platform,source)
            self.screen = AnalyzerScreen(AnalyzerModel(LineStore(directory / "saved_lines.sqlite3"), provider))
        except (sqlite3.Error, OSError) as error:
            return WrappedLabel(text=f"Local storage could not be opened: {error}\n"
                                "Choose a writable SMA_ANALYZER_DATA_DIR and restart.", color=ERROR)
        # SDL2 reports keyboard_height as zero on Android: use measured native
        # surface/inset geometry instead of Kivy's unsupported resize mode.
        Window.softinput_mode = ""
        self.device_frame = DeviceFrame(self.screen)
        if platform == "ios":
            from .ios_runtime import IOSWindow
            self.window_adapter = IOSWindow()
        else:
            self.window_adapter = AndroidWindow()
        Window.bind(on_keyboard=self._on_keyboard)
        if platform in ("android", "ios"):
            try:
                self.window_adapter.start(self._apply_window_metrics)
            except Exception:
                logging.exception("Phone window metrics could not be installed")
        return self.device_frame

    def _apply_window_metrics(self, metrics):
        Clock.schedule_once(lambda _: self.device_frame.apply_metrics(metrics) if not self.screen.closed else None, 0)

    def on_start(self):
        if platform == "android":
            Window.bind(on_flip=self._after_first_flip)

    def _after_first_flip(self, *_):
        Window.unbind(on_flip=self._after_first_flip)
        # on_flip dispatches before SDL swaps buffers. Dismiss on the next
        # clock tick so the first Home or welcome frame is already presented.
        Clock.schedule_once(self._dismiss_android_presplash, 0)

    @staticmethod
    def _dismiss_android_presplash(_):
        try:
            from android.loadingscreen import hide_loading_screen
            hide_loading_screen()
        except Exception:
            logging.exception("Could not dismiss the Android presplash")

    def _on_keyboard(self, _window, key, *_):
        if key == 27 and hasattr(self, "screen"):
            return self.screen.handle_back()
        return False

    def on_pause(self):
        if platform=="ios" and hasattr(self,"window_adapter"):
            self.window_adapter.stop()
        return True

    def on_resume(self):
        from .appearance import refresh_system
        refresh_system()
        if platform=="ios" and hasattr(self,"window_adapter"):
            self.window_adapter.start(self._apply_window_metrics)
        if hasattr(self,"screen"):
            self.screen.resume_cached_prices()
            self.screen.sync_notification_schedule()

    def on_stop(self):
        Window.unbind(on_flip=self._after_first_flip)
        Window.unbind(on_keyboard=self._on_keyboard)
        if hasattr(self, "window_adapter"):
            self.window_adapter.stop()
        if platform=="ios":
            from .ios_runtime import bridge
            bridge().stop()
        if hasattr(self, "screen"):
            self.screen.close()

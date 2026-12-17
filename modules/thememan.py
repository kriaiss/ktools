try:
    from Foundation import NSUserDefaults
except Exception:
    NSUserDefaults = None

_THEME_CACHE = {}
_MANAGER_STYLES_CACHE = {}


def get_is_dark_mode():
    if NSUserDefaults is None:
        return True
    try:
        defaults = NSUserDefaults.standardUserDefaults()
        return defaults.stringForKey_("AppleInterfaceStyle") == "Dark" if defaults else True
    except Exception:
        return True


def get_theme(is_dark):
    key = bool(is_dark)
    cached = _THEME_CACHE.get(key)
    if cached is not None:
        return cached
    bg = "transparent"
    text = "#ffffff" if key else "#000000"
    nav_text = "rgba(255, 255, 255, 120)" if key else "rgba(0, 0, 0, 120)"
    border = "rgba(255, 255, 255, 30)" if key else "rgba(0, 0, 0, 30)"
    item_hover = "rgba(255, 255, 255, 20)" if key else "rgba(0, 0, 0, 10)"
    scroll_handle = "rgba(255, 255, 255, 40)" if key else "rgba(0, 0, 0, 40)"
    scroll_hover = "rgba(255, 255, 255, 70)" if key else "rgba(0, 0, 0, 70)"
    menu_bg = "transparent"

    qss = f"""
    QMenu {{
        background-color: {menu_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 8px;
        padding: 5px;
        font-family: 'Menlo';
    }}
    QMenu::item {{
        padding: 6px 25px 6px 20px;
        background-color: transparent;
        color: {text};
        border-radius: 4px;
        font-family: 'Menlo';
    }}
    QMenu::item:selected {{
        background-color: {item_hover};
    }}
    QMenu::item:disabled {{
        color: {nav_text};
    }}
    QMenu::separator {{
        height: 1px;
        background: {border};
        margin: 4px 10px;
    }}
    QPushButton#PluginTabBtn {{
        color: {nav_text}; background: transparent; border: none;
        font-family: 'Menlo'; font-size: 14px; padding: 8px 12px;
        border-bottom: 2px solid transparent; margin: 0px 2px;
    }}
    QPushButton#PluginTabBtn:checked {{ color: {text}; border-bottom: 2px solid {text}; }}

    QLabel#PluginTitle {{
        font-size: 42px; font-weight: bold; color: {text};
        font-family: 'Menlo';
    }}

    QPushButton#BottomNavBtn {{
        color: {nav_text}; background: transparent; border: none;
        font-family: 'Menlo'; font-size: 13px; padding: 5px 8px;
        border-bottom: 2px solid transparent;
    }}
    QPushButton#BottomNavBtn:checked {{
        color: {text}; border-bottom: 2px solid {text};
    }}
    QScrollBar:vertical {{
        border: none; background: transparent; width: 8px; margin: 0px 2px 0px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {scroll_handle}; border-radius: 4px; min-height: 40px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {scroll_hover};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px; background: none;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
    }}
    QScrollBar:horizontal {{
        height: 0px;
    }}
    """
    _THEME_CACHE[key] = qss
    return qss


def get_manager_extra_styles(is_dark):
    key = bool(is_dark)
    cached = _MANAGER_STYLES_CACHE.get(key)
    if cached is not None:
        return cached
    bg = "transparent"
    text = "#ffffff" if key else "#000000"
    border = "rgba(255,255,255,15)" if key else "rgba(0,0,0,15)"
    st = "rgba(255,255,255,130)" if key else "rgba(0,0,0,155)"
    badge_fg = "rgba(255,255,255,145)" if key else "rgba(0,0,0,170)"
    btn = "rgba(255,255,255,15)" if key else "rgba(0,0,0,10)"
    item_hover = "rgba(255,255,255,25)" if key else "rgba(0,0,0,15)"
    view_bg = "#1e1e1e" if key else "#f0f0f0"
    accent = "#729fcf" if key else "#1a5fb4"
    accent_border = "rgba(114,159,207,70)" if key else "rgba(26,95,180,90)"
    danger = "#ff4444" if key else "#cc0000"
    danger_border = "rgba(255,68,68,60)" if key else "rgba(204,0,0,75)"
    panel_bg = "rgba(255,255,255,8)" if key else "rgba(0,0,0,8)"
    input_bg = "rgba(0,0,0,30)" if key else "rgba(255,255,255,130)"
    input_border = "rgba(255,255,255,30)" if key else "rgba(0,0,0,40)"
    qss = f"""
        QWidget#MainContainer {{
            background: {bg};
            border-radius: 24px;
            border: 1px solid {border};
        }}

        QPushButton#ActionBtn,
        QPushButton#UpdateActionBtn,
        QPushButton#ConfigActionBtn,
        QPushButton#DeleteActionBtn {{
            text-align: center; background: {btn}; border: 1px solid {border};
            color: {text}; font-family: 'Menlo'; font-size: 12px; padding: 6px; border-radius: 6px;
        }}
        QPushButton#UpdateActionBtn {{
            color: {accent}; border-color: {accent_border};
        }}
        QPushButton#UpdateActionBtn[compact="true"] {{
            padding: 5px 12px;
        }}
        QPushButton#ConfigActionBtn {{
            color: {accent}; border-color: {accent_border};
        }}
        QPushButton#DeleteActionBtn {{
            color: {danger}; border-color: {danger_border};
        }}
        QPushButton#ActionBtn:hover,
        QPushButton#UpdateActionBtn:hover,
        QPushButton#ConfigActionBtn:hover,
        QPushButton#DeleteActionBtn:hover {{ background: transparent; }}

        QLabel#VersionBadge {{
            color: {badge_fg}; font-family: 'Menlo'; font-size: 11px;
        }}
        QLabel#VersionBadge[hasUpdate="true"] {{
            color: {accent}; font-weight: bold;
        }}

        QFrame#AddRepoPanel {{
            background: {panel_bg}; border-radius: 8px; padding: 6px;
        }}
        QLineEdit#RepoInput {{
            background: {input_bg}; border: 1px solid {input_border};
            color: {text}; font-family: 'Menlo'; font-size: 12px; padding: 5px; border-radius: 4px;
        }}

        QPushButton#BottomNavBtn {{
            background: transparent; border: none; color: {st}; font-family: 'Menlo'; font-size: 13px; padding: 5px 8px;
        }}
        QPushButton#BottomNavBtn:checked {{ color: {text}; border-bottom: 2px solid {text}; }}

        QLabel#ScreenshotThumb {{
            border-radius: 8px;
            border: 1px solid {border};
            padding: 0px;
            background: transparent;
        }}
        QLabel#ScreenshotThumb:hover {{
            border: 1px solid {st};
        }}

        QLabel#DetailsText {{ color: {st}; font-family: 'Menlo'; font-size: 13px; }}

        QProgressBar#InstallProgress {{
            border: none;
            border-radius: 2px;
            background: {btn};
            height: 4px;
        }}
        QProgressBar#InstallProgress::chunk {{
            background: {text};
            border-radius: 2px;
        }}
        QLabel#InstallStatusLabel {{
            color: {st};
            font-family: 'Menlo';
            font-size: 11px;
        }}
        QTextBrowser#PluginReadme {{
            background: transparent;
            border: none;
            color: {st};
            font-family: 'Menlo';
            font-size: 12px;
        }}
        QFrame#RepoPluginCard {{
            background: {btn};
            border: 1px solid {border};
            border-radius: 10px;
        }}
        QFrame#CoreUpdateBanner {{
            background: {btn};
            border: 1px solid {border};
            border-radius: 10px;
            margin: 2px 15px 0px 10px;
        }}
        QLabel#CoreUpdateLabel {{
            color: {text};
            font-family: 'Menlo';
            font-size: 12px;
        }}
        QPushButton#CoreUpdateBtn {{
            background: {btn};
            border: 1px solid {border};
            color: {text};
            font-family: 'Menlo';
            font-size: 11px;
            font-weight: bold;
            padding: 5px 12px;
            border-radius: 6px;
        }}
        QPushButton#CoreUpdateBtn:hover {{
            background: {item_hover};
        }}
        QPushButton#UpdateBtn {{
            background: rgba(114, 159, 207, 30);
            border: 1px solid rgba(114, 159, 207, 70);
            color: #729fcf;
            font-family: 'Menlo';
            font-size: 11px;
            padding: 4px 10px;
            border-radius: 5px;
        }}
        QPushButton#InstallBtn {{
            background: rgba(100, 220, 100, 30);
            border: 1px solid rgba(100, 220, 100, 70);
            color: #73d216;
            font-family: 'Menlo';
            font-size: 11px;
            padding: 4px 10px;
            border-radius: 5px;
        }}
        QPushButton#RepoDelBtn {{
            background: transparent;
            border: none;
            color: #ff5555;
            font-family: 'Menlo';
            font-size: 15px;
            font-weight: bold;
            padding: 0 4px;
        }}
        QComboBox {{
            background: {btn};
            border: 1px solid {border};
            color: {text};
            font-family: 'Menlo';
            font-size: 12px;
            padding: 4px 10px;
            border-radius: 6px;
            min-width: 140px;
        }}
        QComboBox:hover {{
            border: 1px solid {st};
        }}
        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top right;
            width: 20px;
            border: none;
        }}
        QComboBox::down-arrow {{
            width: 0;
            height: 0;
            border-left: 4px solid transparent;
            border-right: 4px solid transparent;
            border-top: 5px solid {text};
            margin-right: 6px;
        }}
        QComboBox QAbstractItemView {{
            background: {view_bg};
            color: {text};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 4px;
            selection-background-color: {item_hover};
            selection-color: {text};
            outline: none;
            font-family: 'Menlo';
            font-size: 12px;
        }}
        QComboBox QAbstractItemView::item {{
            min-height: 24px;
            padding: 4px 8px;
            border-radius: 4px;
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {item_hover};
        }}
    """
    _MANAGER_STYLES_CACHE[key] = qss
    return qss

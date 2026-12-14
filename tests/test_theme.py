import re

import pytest

from griot import theme

# Read from the module rather than kept as a second copy here: the duplicate
# only ever caught its own staleness when a token was added.
TOKENS = set(theme.TOKENS)


ALL = ["vibranium-night", "vaporwave-mono", "dataterm", "abyssal"]


def test_four_named_themes_exist():
    assert set(theme.THEMES) == set(ALL)


@pytest.mark.parametrize("name", ALL)
def test_every_theme_has_every_token_as_hex(name):
    colors = theme.THEMES[name]["colors"]
    assert set(colors) == TOKENS
    for v in colors.values():
        assert re.fullmatch(r"#[0-9A-F]{6}", v), v


def test_the_two_dark_themes_are_untouched_by_the_dataterm_restyle():
    """select/outline came out of `border`, chrome out of `panel`. For these two
    the new tokens equal what they were carved from, so nothing shifts."""
    for name in ("vibranium-night", "vaporwave-mono"):
        c = theme.THEMES[name]["colors"]
        assert c["bg"] == "#000000"
        assert c["select"] == c["border"], name
        assert c["outline"] == c["border"], name
        assert c["chrome"] == c["panel"], name


def test_dataterm_puts_khaki_in_the_chrome_and_black_in_the_seams():
    c = theme.THEMES["dataterm"]["colors"]
    assert c["chrome"] == "#877254"    # case plastic: title strip, detail bars
    assert c["outline"] == "#877254"   # the frame around a card
    assert c["select"] == "#877254"    # inverse-video selection band
    assert c["border"] == "#000000"    # the seams between panes
    assert c["bg"] == "#140F08"        # lit screen
    # .panel is every status widget, so `panel` carries body text: not the khaki.
    assert c["panel"] == "#1E1710"
    assert c["panel"] != c["chrome"], "khaki must not become a reading surface"
    assert c["select"] != c["border"], "black selection band would be invisible"
    assert c["outline"] != c["border"], "black card frames would be invisible"


def _contrast(a: str, b: str) -> float:
    def lin(c: int) -> float:
        f = c / 255
        return f / 12.92 if f <= 0.04045 else ((f + 0.055) / 1.055) ** 2.4

    def lum(h: str) -> float:
        h = h.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)

    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


TEXT_TIERS = ("text", "muted", "accent", "accent_bright", "secondary", "ok", "err")


@pytest.mark.parametrize("name", ALL)
def test_every_text_tier_clears_aa_on_the_pane_background(name):
    """The tier below body text is what a mid-tone bg kills. Guard it."""
    c = theme.THEMES[name]["colors"]
    for tok in TEXT_TIERS:
        ratio = _contrast(c["bg"], c[tok])
        assert ratio >= 4.5, f"{name}.{tok} {c[tok]} on bg {c['bg']} = {ratio:.2f}:1"


def test_dataterm_card_fill_carries_text_too():
    """`.panel` is every status widget, so `panel` is a reading surface."""
    c = theme.THEMES["dataterm"]["colors"]
    for tok in TEXT_TIERS:
        ratio = _contrast(c["panel"], c[tok])
        assert ratio >= 4.5, f"dataterm.{tok} on panel {c['panel']} = {ratio:.2f}:1"


def test_vaporwave_muted_on_panel_is_a_known_pre_existing_near_miss():
    """Documented, not fixed — out of scope for the dataterm restyle.

    #7A7684 on #101012 is 4.30:1, just under AA. Nudging `muted` two steps
    lighter would clear it; that is a change to a theme nobody asked about.
    """
    c = theme.THEMES["vaporwave-mono"]["colors"]
    assert 4.2 <= _contrast(c["panel"], c["muted"]) < 4.5


@pytest.mark.parametrize("name", ALL)
def test_chrome_text_is_legible_on_chrome_in_every_theme(name):
    """The whole reason the token exists: chrome is near-black in two themes and
    a mid-tone khaki in the third, so the foreground goes opposite ways."""
    c = theme.THEMES[name]["colors"]
    ratio = _contrast(c["chrome"], c["chrome_text"])
    assert ratio >= 4.5, f"{name}: {c['chrome_text']} on {c['chrome']} = {ratio:.2f}:1"


def test_chrome_text_matches_body_text_where_chrome_is_just_the_panel():
    """Carved out of $text; unchanged for the two themes that never needed it."""
    for quiet in ("vibranium-night", "vaporwave-mono"):
        c = theme.THEMES[quiet]["colors"]
        assert c["chrome_text"] == c["text"], quiet
    dark = theme.THEMES["dataterm"]["colors"]
    assert dark["chrome_text"] != dark["text"], "amber on khaki is 2.51:1"


def test_chrome_carries_bold_labels_at_aa_large():
    """Khaki holds bold labels at AA-large, and frames a card visibly."""
    c = theme.THEMES["dataterm"]["colors"]
    assert _contrast(c["chrome"], c["bg"]) >= 3.0
    assert _contrast(c["chrome"], "#000000") >= 3.0   # black label on the strip
    assert _contrast(c["outline"], c["panel"]) >= 3.0  # frame reads against the card


def test_default_is_vibranium_night_unchanged():
    assert theme.ACTIVE == "vibranium-night"
    assert theme.PALETTE["bg"] == "#000000"
    assert theme.PALETTE["panel"] == "#0D1526"
    assert theme.PALETTE["accent"] == "#E3B341"
    assert theme.ACCENT == "#E3B341"
    assert theme.ERR == "#E05561"


def test_vaporwave_and_dataterm_signature_colors():
    assert theme.THEMES["vaporwave-mono"]["colors"]["accent"] == "#FF71CE"
    assert theme.THEMES["dataterm"]["colors"]["accent"] == "#FFD07A"
    assert theme.THEMES["dataterm"]["colors"]["text"] == "#FFB000"


def test_activate_switches_module_constants_and_restores():
    theme.activate("dataterm")
    try:
        assert theme.ACTIVE == "dataterm"
        assert theme.ACCENT == "#FFD07A" and theme.PALETTE["accent"] == "#FFD07A"
        assert theme.SECONDARY == "#E06A2C"
    finally:
        theme.activate("vibranium-night")
    assert theme.ACCENT == "#E3B341"


def test_activate_applies_color_overrides():
    theme.activate("vaporwave-mono", overrides={"accent": "#ff00aa"})
    try:
        assert theme.ACCENT == "#FF00AA"  # normalised to upper-case
        assert theme.TEXT == "#D8D4E0"    # untouched keys keep the theme value
    finally:
        theme.activate("vibranium-night")


def test_activate_rejects_unknown_theme_and_bad_override():
    with pytest.raises(ValueError, match="unknown theme"):
        theme.activate("neon-toaster")
    with pytest.raises(ValueError, match="accent"):
        theme.activate("dataterm", overrides={"accent": "pink"})
    assert theme.ACTIVE == "vibranium-night"  # failed activate leaves state alone


def test_title_case_per_theme():
    assert theme.title("Network") == "Network"           # vibranium: untouched
    theme.activate("dataterm")
    try:
        assert theme.title("Network") == "NETWORK"       # dataterm: upper
    finally:
        theme.activate("vibranium-night")


def test_css_variables_cover_every_token():
    vars_ = theme.css_variables()
    assert set(vars_) == TOKENS
    assert vars_["accent"] == theme.ACCENT


def test_selection_does_not_reuse_the_seam_colour():
    """A theme with black borders must still show a selected row."""
    css = theme.TCSS_PATH.read_text()
    for rule in ("datatable--cursor", "option-list--option-highlighted"):
        assert rule in css
    assert "$select" in css
    # `border` is now purely the tmux seam colour: consumed by bin/griot and
    # center.conf, never by the stylesheet. Cards use $outline instead.
    assert "$border" not in css
    assert "$outline" in css


def test_default_sound_per_theme():
    assert theme.THEMES["dataterm"]["sound"] == {"whir": True, "seek": True}
    for quiet in ("vibranium-night", "vaporwave-mono"):
        assert theme.THEMES[quiet]["sound"] == {"whir": False, "seek": False}


def test_default_sound_follows_the_active_theme():
    theme.activate("dataterm")
    try:
        assert theme.default_sound() == {"whir": True, "seek": True}
    finally:
        theme.activate("vibranium-night")
    assert theme.default_sound() == {"whir": False, "seek": False}


def test_tcss_uses_variables_not_hex():
    css = theme.TCSS_PATH.read_text()
    assert not re.search(r"#[0-9A-Fa-f]{6}", css), "stylesheet must not hardcode colours"
    for tok in ("bg", "panel", "chrome", "outline", "select", "text", "accent",
                "accent_bright"):
        assert f"${tok}" in css


def test_default_animation_per_theme():
    assert theme.THEMES["vibranium-night"]["animation"]["style"] == "beads"
    assert theme.THEMES["vaporwave-mono"]["animation"]["style"] == "scope"
    assert theme.THEMES["dataterm"]["animation"] == {"style": "glyphs", "glyph_set": "hex"}


def test_warp_yaml_carries_palette():
    y = theme.warp_yaml("vaporwave-mono")
    assert "name: Griot Vaporwave Mono" in y
    assert "accent: '#FF71CE'" in y
    assert "background: '#000000'" in y
    assert "foreground: '#D8D4E0'" in y
    # the 16-colour block must be present for Warp to load it
    for k in ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"):
        assert f"{k}: '#" in y


def test_render_template_substitutes_tokens_of_active_theme():
    theme.activate("vaporwave-mono")
    try:
        out = theme.render_template('status-style "bg={{bg}},fg={{muted}}" x={{accent_bright}}')
        assert out == 'status-style "bg=#000000,fg=#7A7684" x=#FFA6E1'
    finally:
        theme.activate("vibranium-night")


def test_render_template_rejects_unknown_token_and_leaves_hash_formats_alone():
    with pytest.raises(ValueError, match="unknown colour token 'neon'"):
        theme.render_template("{{neon}}")
    # tmux format strings like #[fg=...] and #I #W must pass through untouched
    assert theme.render_template("#[fg={{accent}}] #I #W") == f"#[fg={theme.ACCENT}] #I #W"


def test_shipped_templates_have_no_hex_and_render_clean(tmp_path):
    for rel in ("tmux/center.conf", "styles/glow.json"):
        src = (theme.REPO_ROOT / rel).read_text()
        assert not re.search(r"#[0-9A-Fa-f]{6}\b", src), f"{rel} must use {{{{token}}}} placeholders"
        out = theme.render_template(src)
        assert "{{" not in out and theme.ACCENT in out


def test_write_generated_assets(tmp_path):
    paths = theme.write_generated(tmp_path)
    assert {p.name for p in paths} == {"center.conf", "glow.json"}
    for p in paths:
        assert p.exists() and "{{" not in p.read_text()


# ------------------------------------------------------- terminal ramp ------

def test_dataterm_declares_an_amber_ramp_with_no_repeated_slot():
    ramp = theme.terminal_ramp("dataterm")
    assert set(ramp) == {"normal", "bright"}
    for group in ramp.values():
        assert set(group) == set(theme.ANSI_SLOTS)
    every = [*ramp["normal"].values(), *ramp["bright"].values()]
    assert len(every) == len(set(every)), "deriving the ramp put one hex in two slots"


def _lum(h: str) -> float:
    def lin(c: int) -> float:
        f = c / 255
        return f / 12.92 if f <= 0.04045 else ((f + 0.055) / 1.055) ** 2.4
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def test_every_bright_rung_is_lighter_than_its_normal_twin():
    ramp = theme.terminal_ramp("dataterm")
    for slot in theme.ANSI_SLOTS:
        n, b = ramp["normal"][slot], ramp["bright"][slot]
        assert _lum(b) > _lum(n), f"bright {slot} {b} is not lighter than {n}"


def test_every_ramp_rung_is_legible_on_the_dataterm_background():
    """`black` is a background slot; everything else is text at some point."""
    bg = theme.THEMES["dataterm"]["colors"]["bg"]
    ramp = theme.terminal_ramp("dataterm")
    for group in ramp.values():
        for slot, hexv in group.items():
            if slot == "black":
                continue
            assert _contrast(bg, hexv) >= 4.5, f"{slot} {hexv} on {bg}"


@pytest.mark.parametrize("name", ["vibranium-night", "vaporwave-mono"])
def test_the_other_themes_keep_the_derived_ramp(name):
    c = theme.THEMES[name]["colors"]
    ramp = theme.terminal_ramp(name)
    assert ramp["normal"]["black"] == c["panel"]
    assert ramp["normal"]["white"] == c["text"]
    assert ramp["bright"]["white"] == "#FFFFFF"
    assert ramp["bright"]["yellow"] == c["accent_bright"]


def test_warp_yaml_uses_the_declared_ramp():
    y = theme.warp_yaml("dataterm")
    assert "name: Griot Dataterm" in y
    assert "background: '#140F08'" in y
    assert "foreground: '#FFB000'" in y
    assert "red: '#DE4822'" in y      # declared normal red
    assert "red: '#FF3B14'" in y      # declared bright red
    assert "#FFFFFF" not in y, "the amber ramp has no pure white"


def test_tmux_flag_honours_an_explicit_name(capsys):
    """--name used to be silently ignored by --tmux."""
    theme.main(["--tmux", "--name", "dataterm"])
    border, accent = capsys.readouterr().out.split()
    assert border == "#000000" and accent == "#FFD07A"
    theme.main(["--tmux", "--name", "vibranium-night"])
    border, accent = capsys.readouterr().out.split()
    assert border == "#1E3A5F" and accent == "#E3B341"
    theme.activate("vibranium-night")


def test_the_reactor_core_is_the_brightest_token_in_every_theme():
    """The core is the focal point of the widget; if a theme's core is dimmer
    than its own accent, the reactor reads as a hole rather than a source."""
    def luminance(hex_colour: str) -> float:
        r, g, b = (int(hex_colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for name, spec in theme.THEMES.items():
        colours = spec["colors"]
        assert luminance(colours["reactor_core"]) > luminance(colours["accent_bright"]), name
        assert luminance(colours["reactor_core"]) > luminance(colours["reactor"]), name


def test_no_hex_literals_outside_theme_module():
    """Colours come from theme tokens; no other module under src/griot may
    carry its own hex literal. Relocated and widened from the deleted
    tests/test_brain_render.py, which only scanned brain/render.py — once
    that file (and the kitty pipeline around it) is gone, this repo-wide
    scan is the only thing enforcing the constraint at all."""
    for path in sorted((theme.REPO_ROOT / "src" / "griot").rglob("*.py")):
        if path == theme.REPO_ROOT / "src" / "griot" / "theme.py":
            continue
        source = path.read_text()
        assert not re.search(r"#[0-9A-Fa-f]{6}", source), \
            f"{path.relative_to(theme.REPO_ROOT)} carries a hex literal outside theme.py"


# ------------------------------------------------------------------ abyssal --

ABYSSAL = {
    "bg": "#020C10", "panel": "#05161D", "chrome": "#0E2A36", "chrome_text": "#BFE9E2",
    "border": "#000000", "outline": "#12384A", "select": "#103A47",
    "text": "#DDF3F0", "muted": "#86A9AE",
    "accent": "#45E6CC", "accent_bright": "#9BFFF0", "secondary": "#FFB36B",
    "reactor": "#45E6CC", "reactor_core": "#F2FFFD",
    "ok": "#45E6CC", "err": "#FF8A9A",
}


def test_abyssal_uses_the_specs_sixteen_colours_exactly():
    c = theme.THEMES["abyssal"]["colors"]
    assert {k: c[k] for k in ABYSSAL} == ABYSSAL
    assert set(c) == set(ABYSSAL) | {"changed"}


def test_the_changed_token_is_amber_in_abyssal_and_the_accent_everywhere_else():
    assert "changed" in theme.TOKENS
    assert theme.THEMES["abyssal"]["colors"]["changed"] == "#FFB36B"
    for name in ("vibranium-night", "vaporwave-mono", "dataterm"):
        c = theme.THEMES[name]["colors"]
        assert c["changed"] == c["accent"], f"{name}: the map must look as it did"


def test_abyssal_body_and_second_tier_text_clear_aa_on_both_surfaces():
    c = theme.THEMES["abyssal"]["colors"]
    for surface in ("bg", "panel"):
        for tok in ("text", "muted"):
            ratio = _contrast(c[surface], c[tok])
            assert ratio >= 4.5, f"abyssal.{tok} on {surface} = {ratio:.2f}:1"
    assert _contrast(c["chrome"], c["chrome_text"]) >= 4.5


def test_abyssal_only_the_glow_tokens_are_bright_and_chrome_stays_deep():
    c = theme.THEMES["abyssal"]["colors"]
    assert _contrast(c["bg"], c["chrome"]) < 2.0       # bars sit in the water
    assert _contrast(c["bg"], c["accent_bright"]) > 10  # the bloom is the brightest thing


def test_abyssal_selection_and_frames_are_visible():
    c = theme.THEMES["abyssal"]["colors"]
    assert c["select"] != c["border"] and c["outline"] != c["border"]
    assert c["select"] != c["panel"]


def test_abyssal_defaults_to_drift_and_the_hum():
    assert theme.THEMES["abyssal"]["animation"]["style"] == "drift"
    snd = theme.THEMES["abyssal"]["sound"]
    assert snd["ambient"] == "hum" and snd["whir"] is True
    assert snd["clicks"] is False and snd["seek"] is False   # no drive chatter underwater


def test_activating_abyssal_sets_the_changed_constant_and_restores():
    theme.activate("abyssal")
    try:
        assert theme.CHANGED == "#FFB36B" and theme.ACCENT == "#45E6CC"
    finally:
        theme.activate("vibranium-night")
    assert theme.CHANGED == theme.ACCENT

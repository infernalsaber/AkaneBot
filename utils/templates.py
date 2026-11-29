"""Meme/screenshot templates with user-supplied text, drawn with Pillow"""

import io
import json
import math
import random
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from utils.emotion import classify
from utils.usercard import FONT_DIR, font, hex_to_rgb

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "assets" / "templates"
# Per-template layout, fonts, colours and images; font paths are relative to FONT_DIR, images to TEMPLATE_DIR
TEMPLATES_FILE = TEMPLATE_DIR / "templates.json"
if not TEMPLATES_FILE.exists():
    TEMPLATES_FILE = TEMPLATE_DIR / "templates.example.json"
TEMPLATES = json.loads(TEMPLATES_FILE.read_text())
# Site fonts (Chirp, gg sans) and Twemoji are kept locally here, gitignored
VENDOR_DIR = FONT_DIR / "vendor"
TWEMOJI_DIR = VENDOR_DIR / "twemoji"
CJK_FONTS = (
    VENDOR_DIR / "NotoSansCJK-Regular.ttc",
    Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
)
CJK_FONT = next((path for path in CJK_FONTS if path.exists()), None)

CJK = r"\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"
# Wrap points: runs of spaces, single CJK characters, or any other unbroken run
TOKENS = re.compile(rf"\s+|[{CJK}]|[^\s{CJK}]+")
# Kana, kanji, Japanese punctuation and full-width forms: allowed in Beatrice mode, drawn by the CJK fallback
JAPANESE = re.compile(r"[\u3000-\u30ff\u31f0-\u31ff\u4e00-\u9fff\uff00-\uffef]")
# Zalgo: 3+ combining marks stacked on one character
ZALGO = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]{3,}")
VS16 = "\N{VARIATION SELECTOR-16}"

CUSTOM_EMOJI = re.compile(r"<a?:(\w+):(\d+)>")
# Custom emoji stand in as Private Use Area characters, so wrapping and cutting treat each as one glyph
CUSTOM_BASE = 0xF0000
# Colour switches (<red>...</red>) stand in as zero-width Private Use characters, past the custom emoji range
RED_ON, RED_OFF = chr(0x100000), chr(0x100001)
RED_TAG = re.compile(r"<(/?)red>", re.IGNORECASE)
MARKERS = {RED_ON: "red", RED_OFF: None}
MARKER = "marker"
# A straight quote opens at the start or after a space, bracket or colour switch, and closes anywhere else
OPENING_QUOTE = re.compile(rf"(?<![^\s(\[{{<{RED_ON}{RED_OFF}])[\"']")

# Text is laid out and drawn at this scale, then shrunk: Pillow's hinting snaps small-size advances to whole pixels
SUPERSAMPLE = 4


@cache
def cmap_of(path: Path) -> frozenset[int]:
    return frozenset(TTFont(path, fontNumber=0).getBestCmap())


@cache
def twemoji_index() -> tuple[dict[tuple[int, ...], Path], int]:
    """Twemoji files keyed by codepoints (VS16 dropped), and the longest key length"""
    index = {}
    for path in TWEMOJI_DIR.glob("*.png"):
        index[tuple(int(codepoint, 16) for codepoint in path.stem.split("-") if codepoint != "fe0f")] = path
    return index, max(map(len, index), default=0)


@cache
def emoji_image(path: Path, size: int) -> Image.Image:
    return Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


@dataclass
class RichFont:
    """A font with a CJK fallback and inline Twemoji and custom emoji, laid out on one baseline"""

    path: Path
    size: float
    weight: int = 400
    # Emoji height, and how far its bottom sits below the baseline, both in em
    emoji_scale: float = 1.2
    emoji_drop: float = 0.25
    # Stand-in character -> custom emoji image
    custom: dict[str, Image.Image] = field(default_factory=dict)

    def __post_init__(self):
        px = self.size * SUPERSAMPLE
        # The bundled fallbacks are variable fonts, set to `weight`; site fonts are static
        if "VariableFont" in self.path.name:
            self.main = font(self.path, px, self.weight)
        else:
            self.main = ImageFont.truetype(str(self.path), px)
        self.cjk = ImageFont.truetype(str(CJK_FONT), px, index=0) if CJK_FONT else None
        self.cmap = cmap_of(self.path)
        self.ascent = self.main.getmetrics()[0] / SUPERSAMPLE
        self.emoji_px = round(self.size * self.emoji_scale)
        self.emoji_margin = self.size * 0.075

    def emoji_at(self, text: str, i: int) -> tuple[Path, int] | None:
        """The Twemoji for the longest emoji sequence starting at `i`, and the index just past it"""
        index, longest = twemoji_index()
        for end in range(min(len(text), i + longest), i, -1):
            key = tuple(ord(ch) for ch in text[i:end] if ch != VS16)
            # Text-style symbols (©, ®, ‼...) only become emoji when VS16 follows
            if len(key) == 1 and key[0] < 0x2100 and text[end:end + 1] != VS16:
                continue
            if key in index:
                while text[end:end + 1] == VS16:
                    end += 1
                return index[key], end
        return None

    def segments(self, text: str) -> list[tuple]:
        """Runs of (text, font), (emoji image or Twemoji path, None) and (colour switch, MARKER)"""
        runs = []
        i = 0
        while i < len(text):
            ch = text[i]
            emoji = self.emoji_at(text, i)
            if ch in MARKERS:
                runs.append((ch, MARKER))
            elif ch in self.custom:
                runs.append((self.custom[ch], None))
            elif emoji:
                runs.append((emoji[0], None))
                i = emoji[1]
                continue
            else:
                f = self.main if ord(ch) in self.cmap or ch.isspace() or not self.cjk else self.cjk
                if runs and runs[-1][1] is f:
                    runs[-1] = (runs[-1][0] + ch, f)
                else:
                    runs.append((ch, f))
            i += 1
        return runs

    def drawable(self, text: str) -> bool:
        """Whether the main font, Twemoji or custom emoji cover every character (the CJK fallback only for Japanese)"""
        return all(
            ord(ch) in self.cmap or ch.isspace() or (self.cjk and JAPANESE.match(ch))
            for run, f in self.segments(text) if f not in (None, MARKER)
            for ch in run
        )

    def width(self, text: str) -> float:
        return sum(
            f.getlength(run) / SUPERSAMPLE if f else self.emoji_px + 2 * self.emoji_margin
            for run, f in self.segments(text)
            if f is not MARKER
        )

    def wrap(self, text: str, max_w: int, max_lines: int) -> list[str]:
        """Word wrap (per character for CJK and overlong words), cut with an ellipsis past `max_lines`"""
        lines = []
        for para in text.split("\n"):
            line = ""
            for token in TOKENS.findall(para):
                if self.width(line + token) <= max_w:
                    line += token
                    continue
                if line.strip():
                    lines.append(line.rstrip())
                line = "" if token.isspace() else token
                while self.width(line) > max_w:
                    cut = len(line) - 1
                    while cut > 1 and self.width(line[:cut]) > max_w:
                        cut -= 1
                    lines.append(line[:cut])
                    line = line[cut:]
            lines.append(line.strip())
            if len(lines) > max_lines:
                break

        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and self.width(f"{last}…") > max_w:
                last = last[:-1]
            lines[-1] = f"{last.rstrip()}…"
        return lines

    def draw(self, img: Image.Image, x: float, baseline: float, text: str, colour, shadow: int = 0,
             state: str | None = None, style: dict | None = None) -> str | None:
        """`text` from `x` on `baseline`, returning the colour state it ends in; `colour` is one colour or one per state,
        `shadow` offsets a black copy, `style` may add an `outline` (px) and a `gradient` (brightness at the baseline)"""
        colours = colour if isinstance(colour, dict) else {None: colour}
        style = style or {}
        outline = style.get("outline") or 0
        gradient = style.get("gradient") or 1
        pad = outline + 1 if outline else 0
        left, top = math.floor(x) - pad, math.floor(baseline - 2 * self.size)
        w, h = math.ceil(x - left + self.width(text)) + 2 + pad, math.ceil(3 * self.size)
        box = (left, top, left + w, top + h)

        # Glyphs go into one supersampled mask per colour state; emoji are pasted on top afterwards
        masks = {}
        emojis = []
        pen, pen_baseline = (x - left) * SUPERSAMPLE, (baseline - top) * SUPERSAMPLE
        for run, f in self.segments(text):
            if f is MARKER:
                state = MARKERS[run]
            elif f is None:
                pen += self.emoji_margin * SUPERSAMPLE
                emojis.append((left + pen / SUPERSAMPLE, run))
                pen += (self.emoji_px + self.emoji_margin) * SUPERSAMPLE
            else:
                mask = masks.setdefault(state, Image.new("L", (w * SUPERSAMPLE, h * SUPERSAMPLE), 0))
                ImageDraw.Draw(mask).text((pen, pen_baseline), run, font=f, fill=255, anchor="ls")
                pen += f.getlength(run)
        masks = {key: mask.reduce(SUPERSAMPLE) for key, mask in masks.items()}

        for mask in masks.values():
            if outline:
                ring = mask.filter(ImageFilter.MaxFilter(2 * outline + 1)).filter(ImageFilter.GaussianBlur(outline / 3))
                img.paste((0, 0, 0), box, ring)
            if shadow:
                img.paste((0, 0, 0), (left + shadow, top + shadow, left + shadow + w, top + shadow + h), mask)

        local_baseline = baseline - top
        cap_top = local_baseline - self.ascent * 0.7
        for key, mask in masks.items():
            fill = colours[key]
            if gradient != 1:
                # Full brightness down to cap height, fading to `gradient` at the baseline
                column = Image.new("RGB", (1, h))
                for y in range(h):
                    fade = min(1, max(0, (y - cap_top) / (local_baseline - cap_top)))
                    brightness = 1 - (1 - gradient) * fade
                    column.putpixel((0, y), tuple(round(channel * brightness) for channel in colours[key]))
                fill = column.resize((w, h))
            img.paste(fill, box, mask)

        emoji_y = round(baseline + self.size * self.emoji_drop - self.emoji_px)
        square = (self.emoji_px, self.emoji_px)
        for emoji_x, source in emojis:
            if isinstance(source, Path):
                emoji = emoji_image(source, self.emoji_px)
            else:
                # Custom emoji keep their shape, centred in the square like Discord's object-fit: contain
                fitted = ImageOps.contain(source, square, Image.Resampling.LANCZOS)
                emoji = Image.new("RGBA", square, (0, 0, 0, 0))
                emoji.paste(fitted, ((self.emoji_px - fitted.width) // 2, (self.emoji_px - fitted.height) // 2))
            img.paste(emoji, (round(emoji_x), emoji_y), emoji)
        return state


def rich_font(font_cfg: dict, emoji_cfg: dict | None = None, size: float | None = None,
              custom: dict[str, Image.Image] | None = None) -> RichFont:
    """Font from config: its `file` if present (site fonts are optional), else `fallback`"""
    path = FONT_DIR / font_cfg["file"]
    if not path.exists():
        path = FONT_DIR / font_cfg["fallback"]
    emoji_cfg = emoji_cfg or {}
    return RichFont(
        path, size or font_cfg["size"], font_cfg.get("weight", 400),
        emoji_cfg.get("scale", 1.2), emoji_cfg.get("drop", 0.25), custom or {},
    )


def fit_box(cfg: dict, text: str, custom: dict[str, Image.Image]) -> tuple[RichFont, list[str], int]:
    """Font, wrapped lines and line height for `text` in `cfg["box"]`, shrinking through `sizes` until it fits
    (then cut with an ellipsis)"""
    body = cfg["body"]
    left, top, right, bottom = cfg["box"]
    max_w, max_h = right - left, bottom - top
    for size in cfg["sizes"]:
        rf = rich_font(body["font"], body.get("emoji"), size, custom)
        line_h = round(size * cfg["line_gap"])
        max_lines = max_h // line_h
        lines = rf.wrap(text, max_w, max_lines + 1)
        if len(lines) <= max_lines:
            return rf, lines, line_h
    return rf, rf.wrap(text, max_w, max_lines), line_h


def to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_screenshot(cfg: dict, text: str, custom: dict[str, Image.Image]) -> bytes:
    """`text` as the body of a screenshot (e.g. an X post), stretched at `split_y` for each extra line"""
    body = cfg["body"]
    rf = rich_font(body["font"], body.get("emoji"), custom=custom)
    lines = rf.wrap(text, body["right"] - body["left"], body["max_lines"])
    extra_h = round((len(lines) - 1) * body["line_height"])

    # Room for the extra lines: an empty band of the screenshot, opened up at `split_y`
    bg = Image.open(TEMPLATE_DIR / cfg["background"]).convert("RGB")
    split_y = cfg["split_y"]
    img = Image.new("RGB", (bg.width, bg.height + extra_h), hex_to_rgb(cfg["fill"]))
    img.paste(bg.crop((0, 0, bg.width, split_y)), (0, 0))
    img.paste(bg.crop((0, split_y, bg.width, bg.height)), (0, split_y + extra_h))

    for i, line in enumerate(lines):
        rf.draw(img, body["left"], body["baseline"] + i * body["line_height"], line, hex_to_rgb(body["colour"]))
    return to_png(img)


def render_discord(cfg: dict, text: str, custom: dict[str, Image.Image]) -> bytes:
    """`text` as a Discord message from a profile picked by its `rng` weight, with the header drawn from config"""
    body = cfg["body"]
    profiles = cfg["profiles"]
    profile = random.choices(profiles, weights=[profile["rng"] for profile in profiles])[0]
    rf = rich_font(body["font"], body.get("emoji"), custom=custom)
    lines = rf.wrap(text, body["right"] - body["left"], body["max_lines"])
    extra_h = round((len(lines) - 1) * body["line_height"])
    img = Image.new("RGB", (cfg["width"], cfg["height"] + extra_h), hex_to_rgb(cfg["background"]))

    avatar_cfg = cfg["avatar"]
    size = avatar_cfg["size"]
    avatar = ImageOps.fit(Image.open(TEMPLATE_DIR / profile["avatar"]).convert("RGBA"), (size * SUPERSAMPLE,) * 2)
    mask = Image.new("L", avatar.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, *avatar.size), fill=255)
    avatar.putalpha(ImageChops.multiply(avatar.getchannel("A"), mask))
    avatar = avatar.resize((size, size), Image.Resampling.LANCZOS)
    img.paste(avatar, (avatar_cfg["x"], avatar_cfg["y"]), avatar)

    stamp = cfg["timestamp"]
    name_font = rich_font(cfg["name_font"])
    name_font.draw(img, body["left"], cfg["header_baseline"], profile["name"], hex_to_rgb(profile["colour"]))
    stamp_x = body["left"] + name_font.width(profile["name"]) + stamp["gap"]
    rich_font(stamp["font"]).draw(img, stamp_x, cfg["header_baseline"], stamp["text"], hex_to_rgb(stamp["colour"]))

    for i, line in enumerate(lines):
        rf.draw(img, body["left"], body["baseline"] + i * body["line_height"], line, hex_to_rgb(body["colour"]))
    return to_png(img)


def render_dialogue(cfg: dict, text: str, custom: dict[str, Image.Image]) -> bytes:
    """`text` in a visual-novel dialogue box, shrinking until it fits"""
    img = Image.open(TEMPLATE_DIR / cfg["background"]).convert("RGB")
    rf, lines, line_h = fit_box(cfg, text, custom)
    left, top = cfg["box"][:2]
    for i, line in enumerate(lines):
        rf.draw(img, left, top + i * line_h + rf.ascent, line, hex_to_rgb(cfg["body"]["colour"]), cfg.get("shadow", 0))
    return to_png(img)


def render_beatrice(cfg: dict, text: str, custom: dict[str, Image.Image]) -> bytes:
    """`text` (with <red> truths) over the pre-rendered frame for the emotion it reads as"""
    body = cfg["body"]
    too_long, gibberish = cfg["refusals"]["long"], cfg["refusals"]["gibberish"]
    untagged = RED_TAG.sub("", text).strip()
    if len(untagged) > too_long["max_chars"]:
        text, emotion = too_long["text"], too_long["frame"]
    elif ZALGO.search(untagged) or not rich_font(body["font"], size=cfg["sizes"][0], custom=custom).drawable(untagged):
        text, emotion = gibberish["text"], gibberish["frame"]
    else:
        emotion = classify("".join(ch for ch in untagged if ch not in custom))
    frame = TEMPLATE_DIR / cfg["frames"] / f"{emotion}.png"
    if not frame.exists():
        frame = TEMPLATE_DIR / cfg["frames"] / f"{cfg['fallback_frame']}.png"
    img = Image.open(frame).convert("RGB")

    text = RED_TAG.sub(lambda match: RED_OFF if match[1] else RED_ON, text.strip())
    text = OPENING_QUOTE.sub(lambda match: "“" if match[0] == '"' else "‘", text).replace('"', "”").replace("'", "’")
    rf, lines, line_h = fit_box(cfg, text, custom)
    left, top = cfg["box"][:2]
    colours = {None: hex_to_rgb(body["colour"]), "red": hex_to_rgb(body["red"])}
    state = None
    for i, line in enumerate(lines):
        state = rf.draw(img, left, top + i * line_h + rf.ascent, line, colours, state=state, style=body["style"])

    # The game's end-of-text mark, just after the last line
    mark = cfg["end_mark"]
    mark_x = left + rf.width(lines[-1]) + rf.size * 0.2
    mark_y = top + (len(lines) - 1) * line_h + rf.ascent
    rich_font(body["font"], size=rf.size * mark["scale"]).draw(img, mark_x, mark_y, "▼", hex_to_rgb(mark["colour"]))
    return to_png(img)


RENDERERS = {
    "screenshot": render_screenshot,
    "discord": render_discord,
    "dialogue": render_dialogue,
    "beatrice": render_beatrice,
}


def render(name: str, text: str, custom_emoji: dict[str, bytes] | None = None) -> bytes:
    """`text` drawn into the template `name`; `custom_emoji` maps emoji ids to images (codes without one show as :name:)"""
    custom_emoji = custom_emoji or {}
    stand_ins = {emoji_id: chr(CUSTOM_BASE + i) for i, emoji_id in enumerate(custom_emoji)}
    custom = {stand_ins[emoji_id]: Image.open(io.BytesIO(data)).convert("RGBA") for emoji_id, data in custom_emoji.items()}
    text = CUSTOM_EMOJI.sub(lambda match: stand_ins.get(match[2], f":{match[1]}:"), text)
    cfg = TEMPLATES[name]
    return RENDERERS[cfg["style"]](cfg, text, custom)

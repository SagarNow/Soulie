import aiohttp, ast, discord, io, json, math, operator, qrcode, re
from datetime import datetime, timezone
from typing import Optional, Union
from PIL import Image, ImageDraw, ImageFont
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles.moduledrawers.pil import RoundedModuleDrawer
from qrcode.image.styles.colormasks import SolidFillColorMask
from discord import app_commands, AllowedMentions
from discord.ext import commands

# ---------- LOAD CONFIG ----------
with open("config.json", "r") as f:
    config = json.load(f)

BOT_TOKEN    = config["BOT_TOKEN"]
OWNER_IDS    = config["OWNER_IDS"]
GUILD_ID     = config["GUILD_ID"]
UPI_ID       = config["UPI_ID"]
LTC_ADDRESS  = config["LTC_ADDRESS"]
USDT_ADDRESS = config["USDT_ADDRESS"]

# ---------- INTENTS ----------
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(
    command_prefix=".",
    intents=intents,
    help_command=None
)

synced = False

AM_PING_ALL = AllowedMentions(everyone=True, users=True, roles=True)
AM_SAFE     = AllowedMentions(everyone=False, users=True, roles=True)

# ---------- HELPERS ----------

def is_owner():
    async def predicate(ctx):
        if ctx.author.id not in OWNER_IDS:
            await ctx.send("You are not authorised to use this command.", delete_after=5)
            return False
        return True
    return commands.check(predicate)

def slash_owner():
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.user.id not in OWNER_IDS:
            await interaction.response.send_message(
                "You are not authorised to use this command.", ephemeral=True
            )
            return False
        return True
    return app_commands.check(predicate)

def helper_ctx():
    return app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)

# ---------- CALCULATOR ----------

_CALC_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_CALC_UNARY = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_CALC_FUNCS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "pow": pow,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "ceil": math.ceil,
    "floor": math.floor,
    "min": min,
    "max": max,
}

_CALC_CONSTS = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}

def _eval_ast(node):
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name):
        key = node.id.lower()
        if key in _CALC_CONSTS:
            return _CALC_CONSTS[key]
        raise ValueError(f"Unknown symbol: {node.id}")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _CALC_UNARY:
        return _CALC_UNARY[type(node.op)](_eval_ast(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _CALC_OPS:
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or (abs(left) > 1e6 and abs(right) > 20)):
            raise ValueError("Exponent is too large.")
        return _CALC_OPS[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fname = node.func.id.lower()
        if fname in _CALC_FUNCS and not node.keywords:
            args = [_eval_ast(arg) for arg in node.args]
            return _CALC_FUNCS[fname](*args)
        raise ValueError(f"Unsupported function: {node.func.id}")
    raise ValueError("Invalid expression.")

def _eval_math(expression: str):
    cleaned = expression.strip()
    if len(cleaned) > 200:
        raise ValueError("Expression is too long (max 200 characters).")
    cleaned = cleaned.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    cleaned = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", cleaned)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d.(])", r"(\1/100)", cleaned)
    tree = ast.parse(cleaned, mode="eval")
    return _eval_ast(tree)

def _format_calc_result(value) -> str:
    if isinstance(value, bool):
        raise ValueError("Invalid expression.")
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Result is undefined or infinite.")
        if value.is_integer() and abs(value) < 1e15:
            return f"{int(value):,}"
        if abs(value) >= 1e15 or (0 < abs(value) < 1e-6):
            return f"{value:.6g}"
        return f"{value:,.8f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}" if abs(value) < 10**24 else str(value)
    return str(value)

def _build_calc_embed(expression: str, user: discord.abc.User) -> tuple[discord.Embed, bool]:
    try:
        result = _eval_math(expression)
        formatted = _format_calc_result(result)
    except ZeroDivisionError:
        embed = discord.Embed(
            title="Calculation Error",
            description="Cannot divide by zero.",
            color=discord.Color.from_rgb(239, 68, 68),
        )
        embed.set_author(name="Calculator", icon_url=user.display_avatar.url)
        return embed, True
    except Exception:
        embed = discord.Embed(
            title="Invalid Expression",
            description=(
                "Could not evaluate that expression.\n"
                "**Examples:** `250 * 4`, `(15 + 5) / 2`, `18% * 500`, `sqrt(144)`, `2^10`"
            ),
            color=discord.Color.from_rgb(239, 68, 68),
        )
        embed.set_author(name="Calculator", icon_url=user.display_avatar.url)
        return embed, True

    embed = discord.Embed(
        color=discord.Color.from_rgb(59, 130, 246),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(name="Calculator", icon_url=user.display_avatar.url)
    embed.add_field(name="Expression", value=f"```{expression.strip()}```", inline=False)
    embed.add_field(name="Result", value=f"```{formatted}```", inline=False)
    embed.set_footer(text=f"Requested by {user.display_name}")
    return embed, False

# ---------- CRYPTO HELPERS ----------

_CRYPTO_COINS = {
    "ltc":      ("litecoin", "Litecoin", "LTC", "https://assets.coingecko.com/coins/images/2/large/litecoin.png"),
    "litecoin": ("litecoin", "Litecoin", "LTC", "https://assets.coingecko.com/coins/images/2/large/litecoin.png"),
    "btc":      ("bitcoin", "Bitcoin", "BTC", "https://assets.coingecko.com/coins/images/1/large/bitcoin.png"),
    "bitcoin":  ("bitcoin", "Bitcoin", "BTC", "https://assets.coingecko.com/coins/images/1/large/bitcoin.png"),
    "eth":      ("ethereum", "Ethereum", "ETH", "https://assets.coingecko.com/coins/images/279/large/ethereum.png"),
    "ethereum": ("ethereum", "Ethereum", "ETH", "https://assets.coingecko.com/coins/images/279/large/ethereum.png"),
    "sol":      ("solana", "Solana", "SOL", "https://assets.coingecko.com/coins/images/4128/large/solana.png"),
    "solana":   ("solana", "Solana", "SOL", "https://assets.coingecko.com/coins/images/4128/large/solana.png"),
    "usdt":     ("tether", "Tether", "USDT", "https://assets.coingecko.com/coins/images/325/large/Tether.png"),
    "pol":      ("polygon-ecosystem-token", "Polygon", "POL", "https://assets.coingecko.com/coins/images/4713/large/polygon.png"),
    "matic":    ("polygon-ecosystem-token", "Polygon", "POL", "https://assets.coingecko.com/coins/images/4713/large/polygon.png"),
    "doge":     ("dogecoin", "Dogecoin", "DOGE", "https://assets.coingecko.com/coins/images/5/large/dogecoin.png"),
    "xrp":      ("ripple", "XRP", "XRP", "https://assets.coingecko.com/coins/images/44/large/xrp-symbol-white-128.png"),
    "bnb":      ("binancecoin", "BNB", "BNB", "https://assets.coingecko.com/coins/images/825/large/bnb-icon2_2x.png"),
    "trx":      ("tron", "TRON", "TRX", "https://assets.coingecko.com/coins/images/1094/large/tron-logo.png"),
}

_POLYGON_RPC = "https://polygon-bor-rpc.publicnode.com"
_POLYGON_USDT_CONTRACT = "0xc2132D05D31c914a87C6611C10748AEb04B58e8F"

def _fmt_usd(val: float) -> str:
    if val >= 1000:
        return f"${val:,.2f}"
    if val >= 1:
        return f"${val:.2f}"
    if val >= 0.01:
        return f"${val:.4f}"
    return f"${val:.6f}"

def _render_price_chart(prices: list[list[float]], name: str, symbol: str, is_up: bool) -> io.BytesIO:
    w, h = 820, 360
    pad_l, pad_r, pad_t, pad_b = 88, 28, 56, 48
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    line_rgb = (16, 185, 129) if is_up else (239, 68, 68)
    fill_rgba = (*line_rgb, 42)

    img = Image.new("RGBA", (w, h), (24, 24, 27, 255))
    draw = ImageDraw.Draw(img)

    # Subtle outer border
    draw.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=18, outline=(63, 63, 70, 255), width=2)

    title_font = _load_font(20, bold=True)
    axis_font = _load_font(13, bold=False)

    draw.text((pad_l, 22), f"{name} ({symbol}) — 24h Price (USD)", font=title_font, fill=(244, 244, 245, 255))

    vals = [p[1] for p in prices]
    min_p, max_p = min(vals), max(vals)
    span = max_p - min_p
    if span == 0:
        span = max_p * 0.01 or 1.0
    min_p -= span * 0.08
    max_p += span * 0.08
    span = max_p - min_p

    t_min, t_max = prices[0][0], prices[-1][0]
    t_span = (t_max - t_min) or 1.0

    # Horizontal grid + Y labels
    for i in range(5):
        frac = i / 4
        y = int(pad_t + plot_h * (1 - frac))
        p_val = min_p + span * frac
        draw.line([(pad_l, y), (w - pad_r, y)], fill=(39, 39, 42, 255), width=1)
        draw.text((pad_l - 10, y), _fmt_usd(p_val), font=axis_font, fill=(161, 161, 170, 255), anchor="rm")

    # Vertical grid + X time labels (UTC)
    for i in range(5):
        frac = i / 4
        x = int(pad_l + plot_w * frac)
        ts_ms = t_min + t_span * frac
        dt_str = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%H:%M")
        draw.line([(x, pad_t), (x, pad_t + plot_h)], fill=(39, 39, 42, 255), width=1)
        draw.text((x, pad_t + plot_h + 18), dt_str, font=axis_font, fill=(161, 161, 170, 255), anchor="mm")

    draw.text((w - pad_r, pad_t + plot_h + 18), "UTC", font=axis_font, fill=(113, 113, 122, 255), anchor="rm")

    pts = [
        (
            pad_l + ((ts - t_min) / t_span) * plot_w,
            pad_t + (1 - (val - min_p) / span) * plot_h,
        )
        for ts, val in prices
    ]

    # Translucent area fill under curve
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    poly_pts = [(pts[0][0], pad_t + plot_h)] + pts + [(pts[-1][0], pad_t + plot_h)]
    odraw.polygon(poly_pts, fill=fill_rgba)
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    # Price line + latest point dot
    draw.line(pts, fill=(*line_rgb, 255), width=3, joint="curve")
    lx, ly = pts[-1]
    draw.ellipse([(lx - 6, ly - 6), (lx + 6, ly + 6)], fill=(*line_rgb, 255), outline=(255, 255, 255, 255), width=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

async def _build_price_payload(coin_query: str):
    key = coin_query.strip().lower()
    if key not in _CRYPTO_COINS:
        supported = ", ".join(sorted({v[2] for v in _CRYPTO_COINS.values()}))
        embed = discord.Embed(
            title="Unsupported Coin",
            description=f"Could not find `{coin_query}`.\n**Supported:** `{supported}`",
            color=discord.Color.from_rgb(239, 68, 68),
        )
        return embed, None, True

    cg_id, name, symbol, icon_url = _CRYPTO_COINS[key]
    url = f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart?vs_currency=usd&days=1"

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        async with session.get(url, headers={"User-Agent": "Mozilla/5.0"}) as resp:
            if resp.status != 200:
                raise RuntimeError(f"CoinGecko returned HTTP {resp.status}")
            data = await resp.json()

    prices = data.get("prices", [])
    if len(prices) < 2:
        raise RuntimeError("Not enough price data returned.")

    vals = [p[1] for p in prices]
    open_p, current_p = vals[0], vals[-1]
    low_p, high_p = min(vals), max(vals)
    change_pct = ((current_p - open_p) / open_p) * 100 if open_p else 0.0
    is_up = change_pct >= 0
    arrow = "▲" if is_up else "▼"
    sign = "+" if is_up else ""

    chart_buf = _render_price_chart(prices, name, symbol, is_up)
    file = discord.File(chart_buf, filename="price_chart.png")

    embed = discord.Embed(
        title=f"{name} ({symbol}) Price",
        color=discord.Color.from_rgb(16, 185, 129) if is_up else discord.Color.from_rgb(239, 68, 68),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(name=f"{name} • 24h Market", icon_url=icon_url)
    embed.add_field(name="Current", value=f"`{_fmt_usd(current_p)}`", inline=True)
    embed.add_field(name="24h Change", value=f"`{arrow} {sign}{change_pct:.2f}%`", inline=True)
    embed.add_field(name="24h Low / High", value=f"`{_fmt_usd(low_p)}` / `{_fmt_usd(high_p)}`", inline=True)
    embed.set_image(url="attachment://price_chart.png")
    embed.set_footer(text="CoinGecko • 24h USD")
    return embed, file, False

def _is_ltc_address(addr: str) -> bool:
    return bool(re.match(r"^(ltc1[a-z0-9]{30,}|[LM3][a-km-zA-HJ-NP-Z1-9]{25,34})$", addr))

def _is_evm_address(addr: str) -> bool:
    return bool(re.match(r"^0x[a-fA-F0-9]{40}$", addr))

async def _build_balance_payload(raw_address: str):
    addr = raw_address.strip()
    if addr.lower() == "ltc":
        addr = LTC_ADDRESS
    elif addr.lower() == "usdt":
        addr = USDT_ADDRESS

    if _is_ltc_address(addr):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            bal_url = f"https://api.blockcypher.com/v1/ltc/main/addrs/{addr}/balance"
            price_url = "https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd"
            async with session.get(bal_url) as r1, session.get(price_url, headers={"User-Agent": "Mozilla/5.0"}) as r2:
                if r1.status != 200:
                    raise RuntimeError(f"BlockCypher returned HTTP {r1.status}")
                bdata = await r1.json()
                ltc_usd = 0.0
                if r2.status == 200:
                    pdata = await r2.json()
                    ltc_usd = float(pdata.get("litecoin", {}).get("usd", 0.0))

        conf = bdata.get("balance", 0) / 1e8
        unconf = bdata.get("unconfirmed_balance", 0) / 1e8
        final = bdata.get("final_balance", 0) / 1e8
        received = bdata.get("total_received", 0) / 1e8
        sent = bdata.get("total_sent", 0) / 1e8
        n_tx = bdata.get("n_tx", 0)
        unconf_tx = bdata.get("unconfirmed_n_tx", 0)

        embed = discord.Embed(
            title="Litecoin Address Summary",
            description=(
                f"**Address:** `{addr}`\n"
                f"**Transactions:** `{n_tx:,}` • **Unconfirmed:** `{unconf_tx:,}`"
            ),
            color=discord.Color.from_rgb(245, 158, 11),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_author(name="Litecoin (LTC)", icon_url=LTC_ICON_URL)
        embed.add_field(
            name="Balances",
            value=(
                f"**Confirmed:** `{conf:.8f} LTC` (~{_fmt_usd(conf * ltc_usd)})\n"
                f"**Unconfirmed:** `{unconf:.8f} LTC` (~{_fmt_usd(unconf * ltc_usd)})\n"
                f"**Final:** `{final:.8f} LTC` (~{_fmt_usd(final * ltc_usd)})"
            ),
            inline=False,
        )
        embed.add_field(
            name="Totals",
            value=(
                f"**Received:** `{received:.8f} LTC` (~{_fmt_usd(received * ltc_usd)})\n"
                f"**Sent:** `{sent:.8f} LTC` (~{_fmt_usd(sent * ltc_usd)})"
            ),
            inline=False,
        )
        embed.set_footer(text="BlockCypher • CoinGecko")

        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="View on BlockCypher", url=f"https://live.blockcypher.com/ltc/address/{addr}/", style=discord.ButtonStyle.link))
        return embed, view, False

    if _is_evm_address(addr):
        call_data = "0x70a08231" + "00" * 12 + addr[2:].lower()
        payload_usdt = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": _POLYGON_USDT_CONTRACT, "data": call_data}, "latest"]}
        payload_pol = {"jsonrpc": "2.0", "id": 2, "method": "eth_getBalance", "params": [addr, "latest"]}
        price_url = "https://api.coingecko.com/api/v3/simple/price?ids=polygon-ecosystem-token&vs_currencies=usd"

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(_POLYGON_RPC, json=payload_usdt) as r1, \
                       session.post(_POLYGON_RPC, json=payload_pol) as r2, \
                       session.get(price_url, headers={"User-Agent": "Mozilla/5.0"}) as r3:
                if r1.status != 200 or r2.status != 200:
                    raise RuntimeError("Polygon RPC request failed.")
                usdt_res = await r1.json()
                pol_res = await r2.json()
                pol_usd = 0.0
                if r3.status == 200:
                    pdata = await r3.json()
                    pol_usd = float(pdata.get("polygon-ecosystem-token", {}).get("usd", 0.0))

        usdt_bal = int(usdt_res.get("result", "0x0"), 16) / 1e6
        pol_bal = int(pol_res.get("result", "0x0"), 16) / 1e18

        embed = discord.Embed(
            title="USDT (Polygon) Address Summary",
            description=(
                f"**Address:** `{addr}`\n"
                f"**Network:** `Polygon (POS)`"
            ),
            color=discord.Color.from_rgb(130, 71, 229),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_author(name="Tether (USDT) • Polygon", icon_url=USDT_ICON_URL)
        embed.add_field(
            name="Balances",
            value=(
                f"**USDT:** `{usdt_bal:,.2f} USDT` (~{_fmt_usd(usdt_bal)})\n"
                f"**POL (Gas):** `{pol_bal:.4f} POL` (~{_fmt_usd(pol_bal * pol_usd)})"
            ),
            inline=False,
        )
        embed.set_footer(text="Polygon RPC • CoinGecko")

        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="View on Polygonscan", url=f"https://polygonscan.com/address/{addr}", style=discord.ButtonStyle.link))
        return embed, view, False

    embed = discord.Embed(
        title="Invalid Address",
        description=(
            "Please provide a valid **Litecoin (LTC)** or **USDT (Polygon `0x...`)** address.\n"
            "**Tip:** You can also use `.bal ltc` or `.bal usdt` to check the bot's configured addresses."
        ),
        color=discord.Color.from_rgb(239, 68, 68),
    )
    return embed, None, True

# ---------- QR GENERATORS ----------

def make_upi_uri(amount: str):
    return f"upi://pay?pa={UPI_ID}&am={amount}&cu=INR"

def _load_font(size: int, bold: bool = False):
    candidates = (
        ["seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)

def generate_qr(
    data: str,
    title: Optional[str] = None,
    subtitle: Optional[str] = None,
    accent: tuple[int, int, int] = (16, 185, 129),
) -> io.BytesIO:
    qr_obj = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr_obj.add_data(data)
    qr_obj.make(fit=True)

    qr_img = qr_obj.make_image(
        image_factory=StyledPilImage,
        module_drawer=RoundedModuleDrawer(),
        color_mask=SolidFillColorMask(
            back_color=(255, 255, 255),
            front_color=(17, 24, 39),
        ),
    ).convert("RGBA")

    qr_size = 360
    qr_img = qr_img.resize((qr_size, qr_size), Image.Resampling.LANCZOS)

    pad = 28
    qr_box_pad = 18
    header_h = 64 if title else 0
    footer_h = 34 if subtitle else 0
    card_w = qr_size + qr_box_pad * 2 + pad * 2
    card_h = header_h + qr_size + qr_box_pad * 2 + footer_h + pad * 2

    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    # Dark rounded card background with subtle accent border
    draw.rounded_rectangle(
        [(0, 0), (card_w - 1, card_h - 1)],
        radius=28,
        fill=(24, 24, 27, 255),
        outline=(*accent, 180),
        width=3,
    )

    # Top accent pill bar
    draw.rounded_rectangle(
        [(card_w // 2 - 36, 12), (card_w // 2 + 36, 17)],
        radius=3,
        fill=(*accent, 255),
    )

    if title:
        title_font = _load_font(24, bold=True)
        draw.text(
            (card_w // 2, 46),
            title,
            font=title_font,
            fill=(250, 250, 250, 255),
            anchor="mm",
        )

    # Crisp white rounded container for the QR code
    box_x0 = pad
    box_y0 = pad + header_h
    box_x1 = card_w - pad
    box_y1 = box_y0 + qr_size + qr_box_pad * 2
    draw.rounded_rectangle(
        [(box_x0, box_y0), (box_x1, box_y1)],
        radius=22,
        fill=(255, 255, 255, 255),
    )

    # Paste QR code inside white container
    card.paste(qr_img, (box_x0 + qr_box_pad, box_y0 + qr_box_pad), qr_img)

    if subtitle:
        sub_font = _load_font(16, bold=False)
        draw.text(
            (card_w // 2, box_y1 + 26),
            subtitle,
            font=sub_font,
            fill=(161, 161, 170, 255),
            anchor="mm",
        )

    buf = io.BytesIO()
    card.save(buf, format="PNG")
    buf.seek(0)
    return buf

UPI_ICON_URL  = "https://img.icons8.com/color/96/bhim.png"
LTC_ICON_URL  = "https://assets.coingecko.com/coins/images/2/large/litecoin.png"
USDT_ICON_URL = "https://assets.coingecko.com/coins/images/325/large/Tether.png"

def _build_upi_qr(amount: str):
    uri = make_upi_uri(amount)
    buf = generate_qr(
        uri,
        title=f"UPI Pay • ₹{amount}",
        subtitle="Scan with GPay • PhonePe • Paytm • BHIM",
        accent=(16, 185, 129),
    )
    file = discord.File(buf, filename="upi_qr.png")
    embed = discord.Embed(
        title="UPI Payment Request",
        description="Scan the QR code below with any UPI app to complete your payment.",
        color=discord.Color.from_rgb(16, 185, 129),
    )
    embed.set_author(name="UPI Payment", icon_url=UPI_ICON_URL)
    embed.add_field(name="Amount", value=f"**₹{amount}**", inline=True)
    embed.add_field(name="UPI ID", value=f"`{UPI_ID}`", inline=True)
    embed.set_image(url="attachment://upi_qr.png")
    embed.set_footer(text="Tap 'Copy UPI ID' below for quick copy • Instant UPI Transfer")
    return embed, file

def _build_ltc_embed():
    embed = discord.Embed(
        title="Litecoin (LTC) Payment",
        description="Send **LTC** on the **Litecoin** network to the address below.",
        color=discord.Color.from_rgb(245, 158, 11),
    )
    embed.set_author(name="Litecoin (LTC)", icon_url=LTC_ICON_URL)
    embed.set_thumbnail(url=LTC_ICON_URL)
    embed.add_field(name="Asset", value="**LTC**", inline=True)
    embed.add_field(name="Network", value="**Litecoin**", inline=True)
    embed.add_field(name="LTC Address", value=f"`{LTC_ADDRESS}`", inline=False)
    embed.set_footer(text="Tap 'Copy LTC Address' below • Double check the network before sending")
    return embed

def _build_ltc_qr():
    buf = generate_qr(
        f"litecoin:{LTC_ADDRESS}",
        title="Litecoin (LTC)",
        subtitle="Scan with any Litecoin wallet",
        accent=(245, 158, 11),
    )
    file = discord.File(buf, filename="ltc_qr.png")
    embed = _build_ltc_embed()
    embed.set_thumbnail(url=None)
    embed.set_image(url="attachment://ltc_qr.png")
    return embed, file

def _build_usdt_embed():
    embed = discord.Embed(
        title="USDT (Polygon) Payment",
        description="Send **USDT** on the **Polygon (POS)** network to the address below.",
        color=discord.Color.from_rgb(130, 71, 229),
    )
    embed.set_author(name="Tether (USDT) • Polygon", icon_url=USDT_ICON_URL)
    embed.set_thumbnail(url=USDT_ICON_URL)
    embed.add_field(name="Token", value="**USDT**", inline=True)
    embed.add_field(name="Network", value="**Polygon (POS)**", inline=True)
    embed.add_field(name="USDT Address", value=f"`{USDT_ADDRESS}`", inline=False)
    embed.set_footer(text="Tap 'Copy USDT Address' below • Only send via Polygon network!")
    return embed

def _build_usdt_qr():
    buf = generate_qr(
        USDT_ADDRESS,
        title="USDT • Polygon",
        subtitle="Scan with any Polygon / EVM wallet",
        accent=(130, 71, 229),
    )
    file = discord.File(buf, filename="usdt_qr.png")
    embed = _build_usdt_embed()
    embed.set_thumbnail(url=None)
    embed.set_image(url="attachment://usdt_qr.png")
    return embed, file

# ============================================================
#  BUTTON VIEWS
# ============================================================

class UPIView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Copy UPI ID", style=discord.ButtonStyle.success)
    async def paste_upi(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(UPI_ID, ephemeral=True)

class LTCView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Copy LTC Address", style=discord.ButtonStyle.success)
    async def paste_addy(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(LTC_ADDRESS, ephemeral=True)

class USDTView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Copy USDT Address", style=discord.ButtonStyle.success)
    async def paste_usdt(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(USDT_ADDRESS, ephemeral=True)

# ============================================================
#  EMBED BUILDER MODAL
# ============================================================

class EmbedModal(discord.ui.Modal, title="Build Your Embed"):
    embed_title = discord.ui.TextInput(
        label="Title (optional)",
        required=False,
        placeholder="Leave blank to skip"
    )
    description = discord.ui.TextInput(
        label="Description (required)",
        style=discord.TextStyle.paragraph,
        required=True,
        placeholder="Your embed description..."
    )
    footer = discord.ui.TextInput(
        label="Footer (optional)",
        required=False,
        placeholder="Footer text..."
    )
    image_url = discord.ui.TextInput(
        label="Big Image URL (optional)",
        required=False,
        placeholder="https://example.com/image.png"
    )
    color = discord.ui.TextInput(
        label="Color hex (optional, e.g. ff0000)",
        required=False,
        placeholder="00ff99"
    )

    def __init__(self, target_user: discord.User = None, channel: Optional[discord.TextChannel] = None):
        super().__init__()
        self.target_user = target_user
        self.channel     = channel

    async def on_submit(self, interaction: discord.Interaction):
        raw_color = self.color.value.strip().lstrip("#")
        try:
            embed_color = discord.Color(int(raw_color, 16)) if raw_color else discord.Color.blurple()
        except ValueError:
            embed_color = discord.Color.blurple()

        embed = discord.Embed(
            title=self.embed_title.value.strip() or None,
            description=self.description.value,
            color=embed_color
        )

        if self.footer.value.strip():
            embed.set_footer(text=self.footer.value.strip())

        if self.image_url.value.strip():
            embed.set_image(url=self.image_url.value.strip())

        if self.target_user:
            try:
                await self.target_user.send(embed=embed)
                await interaction.response.send_message(
                    f"Embed DM sent to **{self.target_user}**", ephemeral=True
                )
            except discord.Forbidden:
                await interaction.response.send_message(
                    "Cannot DM this user (DMs closed).", ephemeral=True
                )
        else:
            await _send_say_output(interaction, self.channel, embed=embed)

async def _send_say_output(
    interaction: discord.Interaction,
    channel: Optional[discord.TextChannel] = None,
    *,
    content: Optional[str] = None,
    embed: Optional[discord.Embed] = None
):
    if channel is not None:
        try:
            await channel.send(content=content, embed=embed, allowed_mentions=AM_PING_ALL)
            await interaction.response.send_message(f"Sent to {channel.mention}!", ephemeral=True)
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message(
                "Cannot send message to that channel (missing access or permissions).",
                ephemeral=True
            )
        return

    if interaction.guild is not None:
        try:
            await interaction.channel.send(content=content, embed=embed, allowed_mentions=AM_PING_ALL)
            await interaction.response.send_message("Sent!", ephemeral=True)
            return
        except (discord.Forbidden, discord.HTTPException):
            pass

    await interaction.response.send_message(
        content=content, embed=embed, allowed_mentions=AM_PING_ALL
    )

# ============================================================
#  READY EVENT
# ============================================================

@bot.event
async def on_ready():
    global synced
    if not synced:
        guild_obj = discord.Object(id=GUILD_ID)
        guild_cmds = await bot.tree.sync(guild=guild_obj)
        global_cmds = await bot.tree.sync()
        synced = True
        print(f"Synced {len(guild_cmds)} guild + {len(global_cmds)} global command(s)")
    print(f"Bot is online as {bot.user}")
    print(f"Logged in as {bot.user.name} | ID: {bot.user.id}")
    print(f"Serving {len(bot.guilds)} server(s)")

# ============================================================
#  AFK SYSTEM
# ============================================================

afk_users = {}

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.author.id in afk_users:
        _, since_ts = afk_users.pop(message.author.id)
        embed = discord.Embed(
            description=(
                f"Welcome back {message.author.mention} — your **AFK** has been removed.\n"
                f"**Went AFK:** <t:{since_ts}:R>"
            ),
            color=discord.Color.from_rgb(16, 185, 129)
        )
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url
        )
        await message.channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none(),
            delete_after=8
        )

    mentioned_ids = set(u.id for u in message.mentions)
    for uid in mentioned_ids:
        if uid in afk_users:
            reason, since_ts = afk_users[uid]
            user_obj = next((u for u in message.mentions if u.id == uid), None)
            display_name = user_obj.display_name if user_obj else "User"
            mention = user_obj.mention if user_obj else f"<@{uid}>"
            embed = discord.Embed(
                description=(
                    f"{mention} is currently **AFK** (<t:{since_ts}:R>)\n"
                    f"**Reason:** {reason}"
                ),
                color=discord.Color.from_rgb(113, 113, 122)
            )
            embed.set_author(
                name=display_name,
                icon_url=user_obj.display_avatar.url if user_obj else None
            )
            await message.channel.send(
                embed=embed,
                allowed_mentions=discord.AllowedMentions.none()
            )

    await bot.process_commands(message)

# ============================================================
#  PREFIX COMMANDS
# ============================================================

@bot.command()
async def ping(ctx):
    await ctx.send(f"Pong! `{round(bot.latency * 1000)} ms`")

@bot.command()
@is_owner()
async def say(
    ctx,
    channel: Optional[Union[discord.TextChannel, discord.Thread]] = None,
    *,
    message: str
):
    # If no channel mentioned, send in current channel
    target = channel or ctx.channel
    try:
        await ctx.message.delete()
    except Exception:
        pass
    await target.send(message, allowed_mentions=AM_PING_ALL)

@bot.command()
async def avatar(ctx, user: discord.User = None):
    user = user or ctx.author
    embed = discord.Embed()
    embed.set_image(url=user.display_avatar.url)
    await ctx.send(embed=embed)

@bot.command()
async def afk(ctx, *, reason: str = "AFK"):
    since_ts = int(discord.utils.utcnow().timestamp())
    afk_users[ctx.author.id] = (reason, since_ts)
    embed = discord.Embed(
        description=f"{ctx.author.mention} is now **AFK**\n**Reason:** {reason}",
        color=discord.Color.from_rgb(245, 158, 11)
    )
    embed.set_author(
        name=ctx.author.display_name,
        icon_url=ctx.author.display_avatar.url
    )
    embed.set_footer(text="I'll notify anyone who mentions you")
    await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

@bot.command()
@is_owner()
async def dm(ctx, user: discord.User, *, message: str):
    try:
        await user.send(message)
        await ctx.send(f"DM sent to **{user}**")
    except discord.Forbidden:
        await ctx.send("Cannot DM this user (DMs closed).")

# ---- reminder (owner only) ----
# Usage 1: .reminder @user [optional message]
# Usage 2: reply to a message and type .reminder [optional message]
@bot.command()
@is_owner()
async def reminder(
    ctx,
    user: Optional[discord.User] = None,
    *,
    message: Optional[str] = None
):
    # If no user mentioned, try to get from replied message
    if user is None:
        if ctx.message.reference:
            try:
                replied_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
                user = replied_msg.author
            except Exception:
                await ctx.send("Could not find the user. Mention them or reply to their message.", delete_after=5)
                return
        else:
            await ctx.send(
                "Please mention a user or reply to their message.\n"
                "Usage: `.reminder @user [message]` or reply with `.reminder [message]`",
                delete_after=7
            )
            return

    # Get the channel link (the channel where command was used = ticket channel)
    channel_link = f"https://discord.com/channels/{ctx.guild.id}/{ctx.channel.id}"
    guild_icon = ctx.guild.icon.url if ctx.guild and ctx.guild.icon else None

    embed = discord.Embed(
        title="Purchase Reminder",
        description=(
            f"Hey {user.mention},\n\n"
            "Your purchase is currently **incomplete**.\n"
            "Please complete your order soon, otherwise your **ticket will be closed**."
        ),
        color=discord.Color.from_rgb(239, 68, 68),
        timestamp=discord.utils.utcnow()
    )
    if ctx.guild:
        embed.set_author(name=ctx.guild.name, icon_url=guild_icon)
    if guild_icon:
        embed.set_thumbnail(url=guild_icon)

    embed.add_field(name="Ticket Channel", value=f"`#{ctx.channel.name}`", inline=True)
    embed.add_field(name="Status", value="Pending Completion", inline=True)

    if message:
        quoted = "\n".join(f"> {line}" for line in message.splitlines())
        embed.add_field(name="Message", value=quoted, inline=False)

    embed.set_footer(text=f"Sent by {ctx.author.display_name} • Please act soon to avoid ticket closure")

    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="Go to Your Ticket", url=channel_link, style=discord.ButtonStyle.link))

    try:
        await user.send(embed=embed, view=view)
        try:
            await ctx.message.delete()
        except Exception:
            pass
        await ctx.send(f"Reminder sent to **{user}**", delete_after=4)
    except discord.Forbidden:
        await ctx.send(f"Cannot DM **{user}** — their DMs are closed.", delete_after=5)


@bot.command()
async def qr(ctx, amount: str):
    embed, file = _build_upi_qr(amount)
    await ctx.send(embed=embed, file=file, view=UPIView())

@bot.command()
async def ltc(ctx):
    await ctx.send(embed=_build_ltc_embed(), view=LTCView())

@bot.command()
async def ltcqr(ctx):
    embed, file = _build_ltc_qr()
    await ctx.send(embed=embed, file=file, view=LTCView())

@bot.command()
async def usdt(ctx):
    await ctx.send(embed=_build_usdt_embed(), view=USDTView())

@bot.command()
async def usdtqr(ctx):
    embed, file = _build_usdt_qr()
    await ctx.send(embed=embed, file=file, view=USDTView())

@bot.command()
@is_owner()
async def sync(ctx):
    guild_obj = discord.Object(id=GUILD_ID)
    guild_cmds = await bot.tree.sync(guild=guild_obj)
    global_cmds = await bot.tree.sync()
    await ctx.send(
        f"Synced **{len(guild_cmds)}** guild and **{len(global_cmds)}** global slash command(s).",
        delete_after=6
    )

@bot.command(name="calc", aliases=["c", "calculate"])
async def calc(ctx, *, expression: str = None):
    if not expression:
        await ctx.send("Usage: `.calc <expression>` (e.g. `.calc 250 * 4`)", delete_after=6)
        return
    embed, _ = _build_calc_embed(expression, ctx.author)
    await ctx.send(embed=embed)

@bot.command(name="price", aliases=["p", "ltcprice", "ltcp"])
async def price_cmd(ctx, coin: str = "ltc"):
    async with ctx.typing():
        try:
            embed, file, _ = await _build_price_payload(coin)
            if file:
                await ctx.send(embed=embed, file=file)
            else:
                await ctx.send(embed=embed)
        except Exception as e:
            await ctx.send(f"Could not fetch price data: `{e}`", delete_after=6)

@bot.command(name="bal", aliases=["balance"])
async def bal_cmd(ctx, address: str = None):
    if not address:
        await ctx.send("Usage: `.bal <LTC or Polygon 0x address>` (or `.bal ltc` / `.bal usdt`)", delete_after=7)
        return
    async with ctx.typing():
        try:
            embed, view, _ = await _build_balance_payload(address)
            await ctx.send(embed=embed, view=view)
        except Exception as e:
            await ctx.send(f"Could not fetch balance: `{e}`", delete_after=6)

@bot.command(name="help")
async def help_cmd(ctx):
    embed = discord.Embed(title="Bot Commands", color=discord.Color.blurple())
    embed.add_field(
        name="Payment (anyone)",
        value=(
            "`.qr <amount>` — UPI QR\n"
            "`.ltc` — LTC address\n"
            "`.ltcqr` — LTC QR\n"
            "`.usdt` — USDT address\n"
            "`.usdtqr` — USDT QR"
        ),
        inline=False
    )
    embed.add_field(
        name="Owner Only",
        value=(
            "`.say [#channel] <msg>` — Speak as bot\n"
            "`.dm @user <msg>` — DM a user\n"
            "`.reminder @user` — Purchase reminder DM\n"
            "`.reminder` (reply to msg) — Reminder to replied user\n"
            "`/dm` — DM with embed option\n"
            "`/embed` — Send embed in channel\n"
            "`/setstatus` — Change bot status"
        ),
        inline=False
    )
    embed.add_field(
        name="Utility",
        value=(
            "`.ping` — Latency\n"
            "`.avatar [@user]` — Avatar\n"
            "`.afk [reason]` — Set AFK\n"
            "`.calc <expr>` — Calculator\n"
            "`.price [coin]` — 24h crypto price & chart\n"
            "`.bal <address>` — LTC / USDT Polygon balance"
        ),
        inline=False
    )
    await ctx.send(embed=embed)

# ============================================================
#  SLASH COMMANDS
# ============================================================

@bot.tree.command(name="ping", description="Check latency")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def ping_slash(interaction: discord.Interaction):
    await interaction.response.send_message(f"Pong! `{round(bot.latency * 1000)} ms`")

@bot.tree.command(name="say", description="Say something as the bot (owner only)")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@slash_owner()
@app_commands.describe(
    message="Message to send",
    channel="Channel to send in (optional, defaults to current chat)"
)
async def say_slash(
    interaction: discord.Interaction,
    message: str,
    channel: Optional[discord.TextChannel] = None
):
    await _send_say_output(interaction, channel, content=message)

@bot.tree.command(name="avatar", description="Show a user's avatar")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def avatar_slash(interaction: discord.Interaction, user: discord.User = None):
    user = user or interaction.user
    embed = discord.Embed()
    embed.set_image(url=user.display_avatar.url)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="qr", description="Generate UPI QR code for a payment")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(amount="Amount in INR (e.g. 50)")
async def qr_slash(interaction: discord.Interaction, amount: str):
    embed, file = _build_upi_qr(amount)
    await interaction.response.send_message(embed=embed, file=file, view=UPIView())

@bot.tree.command(name="ltc", description="Get the Litecoin payment address")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def ltc_slash(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_build_ltc_embed(), view=LTCView())

@bot.tree.command(name="ltcqr", description="Get Litecoin QR code")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def ltcqr_slash(interaction: discord.Interaction):
    embed, file = _build_ltc_qr()
    await interaction.response.send_message(embed=embed, file=file, view=LTCView())

@bot.tree.command(name="usdt", description="Get the USDT (Polygon) payment address")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def usdt_slash(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_build_usdt_embed(), view=USDTView())

@bot.tree.command(name="usdtqr", description="Get USDT (Polygon) QR code")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def usdtqr_slash(interaction: discord.Interaction):
    embed, file = _build_usdt_qr()
    await interaction.response.send_message(embed=embed, file=file, view=USDTView())

@bot.tree.command(name="dm", description="Send a DM to a user (owner only)")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@slash_owner()
@app_commands.describe(
    user="The user to DM",
    message="Plain text message (skip if using embed)",
    use_embed="Set True to build a rich embed instead"
)
async def dm_slash(
    interaction: discord.Interaction,
    user: discord.User,
    message: str = None,
    use_embed: bool = False
):
    if use_embed:
        modal = EmbedModal(target_user=user)
        await interaction.response.send_modal(modal)
        return

    if not message:
        await interaction.response.send_message(
            "Provide a `message` or set `use_embed: True`.", ephemeral=True
        )
        return

    try:
        await user.send(message)
        await interaction.response.send_message(f"DM sent to **{user}**", ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message("Cannot DM this user (DMs closed).", ephemeral=True)

@bot.tree.command(name="embed", description="Build and send a custom embed (owner only)")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@slash_owner()
@app_commands.describe(channel="Channel to send in (optional, defaults to current chat)")
async def embed_slash(
    interaction: discord.Interaction,
    channel: Optional[discord.TextChannel] = None
):
    modal = EmbedModal(channel=channel)
    await interaction.response.send_modal(modal)

@bot.tree.command(name="calc", description="Calculate a math expression")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(expression="Math expression (e.g. 250 * 4, 18% * 500, sqrt(144))")
async def calc_slash(interaction: discord.Interaction, expression: str):
    embed, is_error = _build_calc_embed(expression, interaction.user)
    await interaction.response.send_message(embed=embed, ephemeral=is_error)

@bot.tree.command(name="price", description="Check 24h crypto price & chart (default: LTC)")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(coin="Coin symbol (e.g. ltc, btc, eth, sol, pol)")
async def price_slash(interaction: discord.Interaction, coin: str = "ltc"):
    await interaction.response.defer()
    try:
        embed, file, _ = await _build_price_payload(coin)
        if file:
            await interaction.followup.send(embed=embed, file=file)
        else:
            await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(f"Could not fetch price data: `{e}`", ephemeral=True)

@bot.tree.command(name="bal", description="Check balance for an LTC or USDT (Polygon) address")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(address="LTC address, Polygon 0x address, or 'ltc'/'usdt'")
async def bal_slash(interaction: discord.Interaction, address: str):
    await interaction.response.defer()
    try:
        embed, view, _ = await _build_balance_payload(address)
        if view:
            await interaction.followup.send(embed=embed, view=view)
        else:
            await interaction.followup.send(embed=embed)
    except Exception as e:
        await interaction.followup.send(f"Could not fetch balance: `{e}`", ephemeral=True)

@bot.tree.command(name="help", description="Show all commands")
@helper_ctx()
@app_commands.allowed_installs(guilds=True, users=True)
async def help_slash(interaction: discord.Interaction):
    embed = discord.Embed(title="Bot Commands", color=discord.Color.blurple())
    embed.add_field(
        name="Payment (anyone)",
        value=(
            "`/qr` `.qr <amount>` — UPI QR\n"
            "`/ltc` `.ltc` — LTC address\n"
            "`/ltcqr` `.ltcqr` — LTC QR\n"
            "`/usdt` `.usdt` — USDT address\n"
            "`/usdtqr` `.usdtqr` — USDT QR"
        ),
        inline=False
    )
    embed.add_field(
        name="Owner Only",
        value=(
            "`/say` `.say` — Speak as bot\n"
            "`/dm` `.dm` — DM a user (+ embed option)\n"
            "`/embed` — Send embed in channel\n"
            "`/setstatus` — Change bot status"
        ),
        inline=False
    )
    embed.add_field(
        name="Utility",
        value=(
            "`/ping` `.ping` — Latency\n"
            "`/avatar` `.avatar` — Avatar\n"
            "`.afk [reason]` — Set AFK\n"
            "`/calc` `.calc` — Calculator\n"
            "`/price` `.price` — 24h crypto price & chart\n"
            "`/bal` `.bal` — LTC / USDT Polygon balance"
        ),
        inline=False
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)

# ============================================================
#  SETSTATUS (guild-only, owner only)
# ============================================================

@bot.tree.command(
    name="setstatus",
    description="Change bot status and activity (owner only)",
    guild=discord.Object(id=GUILD_ID)
)
@app_commands.choices(
    status=[
        app_commands.Choice(name="Online",    value="online"),
        app_commands.Choice(name="Idle",      value="idle"),
        app_commands.Choice(name="DND",       value="dnd"),
        app_commands.Choice(name="Invisible", value="invisible"),
    ],
    activity_type=[
        app_commands.Choice(name="Playing",   value="playing"),
        app_commands.Choice(name="Listening", value="listening"),
        app_commands.Choice(name="Watching",  value="watching"),
        app_commands.Choice(name="Streaming", value="streaming"),
    ]
)
@app_commands.describe(
    status="Bot online status",
    activity_type="Activity type",
    activity_text="Activity text to display"
)
async def setstatus(
    interaction: discord.Interaction,
    status: app_commands.Choice[str],
    activity_type: app_commands.Choice[str] = None,
    activity_text: str = None
):
    if interaction.user.id not in OWNER_IDS:
        await interaction.response.send_message("Owner only.", ephemeral=True)
        return

    status_map = {
        "online":    discord.Status.online,
        "idle":      discord.Status.idle,
        "dnd":       discord.Status.dnd,
        "invisible": discord.Status.invisible,
    }
    discord_status = status_map[status.value]
    activity_obj   = None

    if activity_type and activity_text:
        if activity_type.value == "playing":
            activity_obj = discord.Game(name=activity_text)
        elif activity_type.value == "listening":
            activity_obj = discord.Activity(type=discord.ActivityType.listening, name=activity_text)
        elif activity_type.value == "watching":
            activity_obj = discord.Activity(type=discord.ActivityType.watching, name=activity_text)
        elif activity_type.value == "streaming":
            activity_obj = discord.Streaming(name=activity_text, url="https://www.twitch.tv/twitch")

    await bot.change_presence(status=discord_status, activity=activity_obj)
    await interaction.response.send_message("Status updated!", ephemeral=True)

# ============================================================
#  RUN
# ============================================================

bot.run(BOT_TOKEN)

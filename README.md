# Soulie — Discord Payment, Crypto & Utility Bot

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?style=for-the-badge&logo=discord&logoColor=white)
![Pillow](https://img.shields.io/badge/Pillow-PIL-10B981?style=for-the-badge)
![aiohttp](https://img.shields.io/badge/aiohttp-Async_HTTP-2C5BB4?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge)

A multi-purpose, async Discord bot built with **discord.py** that streamlines digital payments (UPI, Litecoin, USDT on Polygon), real-time crypto market tracking with custom-rendered 24h charts, on-chain address balance lookups, and server/DM utility workflows. Supports both **Guild-Installed** and **User-Installed** slash commands across servers and DMs.

---

## Key Engineering Highlights

- **Custom QR Payment Cards (`Pillow` + `qrcode`)**: Generates high-contrast, rounded-module QR codes embedded inside dark-mode payment cards with brand accents and one-click copy buttons.
- **24h Crypto Price Charts (`aiohttp` + `Pillow`)**: Fetches live 24-hour market data from CoinGecko asynchronously and renders dark-themed PNG line charts with translucent area fills and dynamic trend coloring.
- **Zero-Key On-Chain Balance Lookups**: Queries **BlockCypher** for Litecoin UTXO balances/totals and **Polygon JSON-RPC** (`eth_call` `balanceOf` + `eth_getBalance`) for USDT (POS) and POL balances.
- **AST-Safe Expression Evaluator**: Implements a sandboxed math parser using Python's `ast` module (no `eval()`), supporting percentages, exponents, constants, and math functions.
- **Hybrid Context Delivery**: Slash commands use `allowed_installs(guilds=True, users=True)` and `allowed_contexts(guilds=True, dms=True, private_channels=True)` with automatic fallback between `channel.send` and interaction responses for seamless execution in friends' DMs.

---

## Screenshots

| UPI QR Payment Card | USDT (Polygon) Payment | 24h Crypto Price & Chart |
| :---: | :---: | :---: |
| ![UPI QR Payment](assets/upi-qr.jpg) | ![USDT Polygon Payment](assets/usdt-polygon.png) | ![LTC 24h Price Chart](assets/ltc-price.png) |

| AFK Status System | Hybrid Command Menu |
| :---: | :---: |
| ![AFK System](assets/afk-system.png) | ![Help Commands](assets/help-commands.png) |

---

## Commands

### Payment Commands
| Command | Description |
| :--- | :--- |
| `/qr <amount>` · `.qr <amount>` | Generates a styled UPI payment card with dynamic amount QR and copy button |
| `/ltc` · `.ltc` | Displays Litecoin (LTC) payment address with copy button |
| `/ltcqr` · `.ltcqr` | Generates a Litecoin QR payment card |
| `/usdt` · `.usdt` | Displays USDT (Polygon POS) payment address with copy button |
| `/usdtqr` · `.usdtqr` | Generates a USDT (Polygon) QR payment card |

### Crypto Market & On-Chain
| Command | Description |
| :--- | :--- |
| `/price [coin]` · `.price [coin]` | Live price, 24h change, low/high, and 24h USD chart (default: `ltc`; supports `btc`, `eth`, `sol`, `pol`, `usdt`, `doge`, `xrp`, `bnb`, `trx`) |
| `/bal <address>` · `.bal <address>` | Checks confirmed/unconfirmed balances & totals for Litecoin (`ltc1`/`L`/`M`) or USDT + POL on Polygon (`0x...`) |

### Utility & Owner Commands
| Command | Description |
| :--- | :--- |
| `/calc <expr>` · `.calc <expr>` | Safe math calculator supporting arithmetic, `%`, powers, and math functions |
| `.afk [reason]` | Sets AFK status with relative timestamp (`<t:ts:R>`); notifies mentioners and auto-clears on return |
| `/ping` · `/avatar` · `/help` | Latency check, user avatar viewer, and interactive command directory |
| `/say` · `/embed` · `/dm` · `.reminder` · `/setstatus` | Owner-only messaging, modal embed builder, ticket DM reminders with jump button, and presence controls |

---

## Project Structure

```text
SagarHelperBot/
├── assets/                 # Screenshots for documentation
│   ├── upi-qr.jpg
│   ├── usdt-polygon.png
│   ├── ltc-price.png
│   ├── afk-system.png
│   └── help-commands.png
├── main.py                 # Bot entry point, commands, UI views/modals, chart & QR renderers
├── config.example.json     # Safe configuration template
├── requirements.txt        # Python dependencies
├── .gitignore              # Excludes secrets (config.json), venv, and cache files
├── LICENSE                 # MIT License
└── README.md               # Project documentation
```

---

## Setup & Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/SagarNow/Soulie.git
   cd Soulie
   ```

2. **Create a virtual environment & install dependencies**
   ```bash
   python -m venv venv
   # Windows
   venv\Scripts\activate
   # macOS / Linux
   source venv/bin/activate

   pip install -r requirements.txt
   ```

3. **Configure credentials**
   Copy `config.example.json` to `config.json` and fill in your bot token, owner IDs, guild ID, and payment addresses:
   ```bash
   cp config.example.json config.json
   ```
   > **Note:** `config.json` is listed in `.gitignore` so your bot token and personal details are never committed.

4. **Run the bot**
   ```bash
   python main.py
   ```

---

## License

This project is licensed under the [MIT License](LICENSE).
